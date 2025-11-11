#!/usr/bin/env python3
# improved_ghost_tracker.py
# Rework by assistant — versión mejorada del script original
# Requisitos: pip install requests phonenumbers   (phonenumbers es opcional)

from __future__ import annotations
import sys
import os
import time
import json
import ipaddress
import logging
from typing import Dict, Optional, List
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests

# Intentamos importar phonenumbers; si no está, seguimos sin romper.
try:
    import phonenumbers
    from phonenumbers import carrier, geocoder, timezone as ptimezone
    PHONENUMBERS_AVAILABLE = True
except Exception:
    PHONENUMBERS_AVAILABLE = False

# -------------------------
# Config / constantes
# -------------------------
REQUEST_TIMEOUT = 6  # segundos por request
MAX_WORKERS = 8  # concurrencia para username-scan
USER_AGENT = "Mozilla/5.0 (compatible; GhostTracker/1.0; +https://example.local/)"
DEFAULT_HEADERS = {"User-Agent": USER_AGENT, "Accept": "text/html,application/json;q=0.9,*/*;q=0.8"}
SOCIAL_SITES = [
    ("Facebook", "https://www.facebook.com/{}"),
    ("Twitter", "https://www.twitter.com/{}"),
    ("Instagram", "https://www.instagram.com/{}"),
    ("LinkedIn", "https://www.linkedin.com/in/{}"),
    ("GitHub", "https://www.github.com/{}"),
    ("Pinterest", "https://www.pinterest.com/{}"),
    ("Tumblr", "https://{}.tumblr.com/"),
    ("Youtube", "https://www.youtube.com/{}"),
    ("SoundCloud", "https://soundcloud.com/{}"),
    ("Snapchat", "https://www.snapchat.com/add/{}"),
    ("TikTok", "https://www.tiktok.com/@{}"),
    ("Behance", "https://www.behance.net/{}"),
    ("Medium", "https://www.medium.com/@{}"),
    ("Quora", "https://www.quora.com/profile/{}"),
    ("Flickr", "https://www.flickr.com/people/{}"),
    ("Twitch", "https://www.twitch.tv/{}"),
    ("Dribbble", "https://www.dribbble.com/{}"),
    ("Product Hunt", "https://www.producthunt.com/@{}"),
    ("Telegram", "https://t.me/{}"),
]

# -------------------------
# Logging
# -------------------------
logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')


# -------------------------
# Utilidades
# -------------------------
def clear_screen():
    if os.name == "nt":
        os.system("cls")
    else:
        os.system("clear")


def safe_get(session: requests.Session, url: str, **kwargs) -> Optional[requests.Response]:
    """Get with timeout, headers and basic exception handling."""
    try:
        resp = session.get(url, timeout=REQUEST_TIMEOUT, headers=DEFAULT_HEADERS, **kwargs)
        return resp
    except requests.RequestException as e:
        logging.debug("Request failed %s -> %s", url, e)
        return None


def validate_ip(ip_str: str) -> bool:
    try:
        ipaddress.ip_address(ip_str)
        return True
    except ValueError:
        return False


# -------------------------
# IP TRACKING
# -------------------------
@dataclass
class IPInfo:
    ip: str
    raw: Dict

    @property
    def lat(self) -> Optional[float]:
        try:
            return float(self.raw.get("latitude"))
        except Exception:
            return None

    @property
    def lon(self) -> Optional[float]:
        try:
            return float(self.raw.get("longitude"))
        except Exception:
            return None

    def google_maps_url(self, zoom: int = 8) -> Optional[str]:
        if self.lat is None or self.lon is None:
            return None
        return f"https://www.google.com/maps/@{self.lat:.6f},{self.lon:.6f},{zoom}z"


def fetch_ip_info(ip: str, session: Optional[requests.Session] = None) -> Optional[IPInfo]:
    """Consulta ipwho.is con manejo de errores y timeouts"""
    if session is None:
        session = requests.Session()
    url = f"https://ipwho.is/{ip}"
    resp = safe_get(session, url)
    if not resp or resp.status_code != 200:
        logging.warning("No se pudo obtener info para IP %s (status: %s)", ip, getattr(resp, "status_code", None))
        return None
    try:
        data = resp.json()
    except ValueError:
        logging.warning("Respuesta no JSON para IP %s", ip)
        return None
    return IPInfo(ip=ip, raw=data)


def pretty_print_ipinfo(info: IPInfo):
    r = info.raw
    print("\n==== IP Information ====")
    print(f"IP Target     : {info.ip}")
    print(f"Type          : {r.get('type')}")
    print(f"Country       : {r.get('country')} ({r.get('country_code')})")
    print(f"Region        : {r.get('region')} ({r.get('region_code')})")
    print(f"City          : {r.get('city')}")
    print(f"Latitude      : {r.get('latitude')}")
    print(f"Longitude     : {r.get('longitude')}")
    maps = info.google_maps_url()
    if maps:
        print(f"Maps          : {maps}")
    print(f"ISP / Org     : {r.get('connection', {}).get('isp')} / {r.get('connection', {}).get('org')}")
    print(f"ASN           : {r.get('connection', {}).get('asn')}")
    print(f"Timezone      : {r.get('timezone', {}).get('id')} {r.get('timezone', {}).get('utc')}")
    print(f"Is EU         : {r.get('is_eu')}")
    print("========================\n")


# -------------------------
# PHONE INFO (opcional)
# -------------------------
def phone_info(number: str, default_region: str = "ID") -> Optional[Dict]:
    if not PHONENUMBERS_AVAILABLE:
        logging.warning("phonenumbers no está instalado. Instala con: pip install phonenumbers")
        return None
    try:
        parsed = phonenumbers.parse(number, default_region)
    except Exception as e:
        logging.warning("Error al parsear número: %s", e)
        return None

    try:
        region_code = phonenumbers.region_code_for_number(parsed)
        provider = carrier.name_for_number(parsed, "en")
        location = geocoder.description_for_number(parsed, "en")
        is_valid = phonenumbers.is_valid_number(parsed)
        is_possible = phonenumbers.is_possible_number(parsed)
        fmt_international = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.INTERNATIONAL)
        fmt_e164 = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
        tzs = ptimezone.time_zones_for_number(parsed)
        return {
            "location": location,
            "region_code": region_code,
            "provider": provider,
            "valid": is_valid,
            "possible": is_possible,
            "international": fmt_international,
            "e164": fmt_e164,
            "timezones": tzs,
            "number_type": phonenumbers.number_type(parsed),
            "country_code": parsed.country_code,
            "national_number": parsed.national_number,
        }
    except Exception as e:
        logging.debug("Error obteniendo info del teléfono: %s", e)
        return None


def pretty_print_phoneinfo(info: Dict):
    if not info:
        print("No hay información de teléfono disponible.")
        return
    print("\n==== Phone Information ====")
    print(f"Location       : {info['location']}")
    print(f"Region code    : {info['region_code']}")
    print(f"Provider       : {info['provider']}")
    print(f"Valid          : {info['valid']}")
    print(f"Possible       : {info['possible']}")
    print(f"International  : {info['international']}")
    print(f"E.164          : {info['e164']}")
    print(f"Timezones      : {', '.join(info['timezones']) if info['timezones'] else 'N/A'}")
    ttype = info['number_type']
    tname = "Mobile" if ttype == phonenumbers.PhoneNumberType.MOBILE else ("Fixed line" if ttype == phonenumbers.PhoneNumberType.FIXED_LINE else "Other")
    print(f"Type           : {tname}")
    print("============================\n")


# -------------------------
# USERNAME TRACKER (concurrent)
# -------------------------
@dataclass
class UsernameResult:
    site: str
    url: str
    found: bool
    status_code: Optional[int]


def check_username_on_site(session: requests.Session, site_name: str, site_pattern: str, username: str, allow_redirects: bool = True) -> UsernameResult:
    url = site_pattern.format(username)
    resp = safe_get(session, url, allow_redirects=allow_redirects)
    if resp is None:
        return UsernameResult(site=site_name, url=url, found=False, status_code=None)

    # Heurística mejorada: 200 no siempre significa "existe", así que hacemos algunas comprobaciones básicas.
    status = resp.status_code
    text = resp.text.lower()[:1000]  # primeras 1000 chars para heurística rápida
    found = False

    if status == 200:
        # páginas que claramente muestran "not found" o "page not found"
        negatives = ["not found", "page not found", "this page isn't available", "sorry, this page isn't available", "404", "profile not found"]
        if any(n in text for n in negatives):
            found = False
        else:
            # si la respuesta contiene el username o rutas claras podría indicar existencia
            if username.lower() in text:
                found = True
            else:
                # si hay una redirección a login o similar, no confiar en status 200
                if "login" in text or "sign in" in text:
                    found = False
                else:
                    # asumimos posible existencia, pero marcamos que es heurístico
                    found = True
    elif status in (301, 302):
        found = True
    elif status == 401 or status == 403:
        found = False
    elif status == 404:
        found = False
    else:
        # Otros códigos: conservador
        found = False

    return UsernameResult(site=site_name, url=url, found=found, status_code=status)


def scan_username(username: str, sites: List[tuple] = SOCIAL_SITES, workers: int = MAX_WORKERS, session: Optional[requests.Session] = None) -> List[UsernameResult]:
    if session is None:
        session = requests.Session()
    results: List[UsernameResult] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(check_username_on_site, session, sname, spattern, username): (sname, spattern) for sname, spattern in sites}
        for fut in as_completed(futures):
            try:
                res = fut.result()
                results.append(res)
            except Exception as e:
                logging.debug("Error en scan: %s", e)
    return results


def pretty_print_username_results(results: List[UsernameResult]):
    print("\n==== Username Scan Results ====")
    for r in results:
        if r.found:
            print(f"[+] {r.site}: POSSIBLE ({r.status_code}) -> {r.url}")
        else:
            print(f"[-] {r.site}: Not found ({r.status_code})")
    print("===============================\n")


# -------------------------
# CLI / Menú básico
# -------------------------
MENU = {
    1: "IP Tracker",
    2: "Show Your IP",
    3: "Phone Number Tracker",
    4: "Username Tracker",
    0: "Exit"
}


def show_menu():
    clear_screen()
    print("==== GHOST TRACKER (improved) ====")
    for k, v in MENU.items():
        print(f"[{k}] {v}")
    print("==================================")


def option_show_ip(session: requests.Session):
    try:
        resp = safe_get(session, "https://api.ipify.org?format=json")
        if not resp or resp.status_code != 200:
            print("No se pudo obtener la IP pública.")
            return
        j = resp.json()
        print("\nYour public IP:", j.get("ip"))
    except Exception as e:
        logging.debug("Error mostrando IP:", e)


def option_ip_tracker(session: requests.Session):
    ip = input("Enter IP target: ").strip()
    if not validate_ip(ip):
        print("IP inválida. Intenta con una IP tipo: 8.8.8.8")
        return
    info = fetch_ip_info(ip, session=session)
    if not info:
        print("No se obtuvo información para esa IP.")
        return
    pretty_print_ipinfo(info)


def option_phone_tracker(session: requests.Session):
    if not PHONENUMBERS_AVAILABLE:
        print("Módulo phonenumbers no instalado. Para usar esta función instala: pip install phonenumbers")
        return
    num = input("Enter phone number (ej. +6281xxxx): ").strip()
    info = phone_info(num)
    if not info:
        print("No se pudo obtener información del número.")
        return
    pretty_print_phoneinfo(info)


def option_username_tracker(session: requests.Session):
    username = input("Enter username to scan: ").strip()
    if not username:
        print("Username vacío.")
        return
    print("Scanning sites (heuristic, may yield false positives)...")
    results = scan_username(username, session=session)
    pretty_print_username_results(results)


def main_loop():
    session = requests.Session()
    # mount a simple retry strategy if desired (optional)
    try:
        while True:
            show_menu()
            try:
                choice = int(input("Select option: "))
            except ValueError:
                print("Introduce un número válido.")
                time.sleep(1)
                continue

            if choice == 0:
                print("Bye.")
                break
            elif choice == 1:
                option_ip_tracker(session)
            elif choice == 2:
                option_show_ip(session)
            elif choice == 3:
                option_phone_tracker(session)
            elif choice == 4:
                option_username_tracker(session)
            else:
                print("Opción no válida.")
            input("\nPress Enter to continue...")
    finally:
        session.close()


if __name__ == "__main__":
    try:
        main_loop()
    except KeyboardInterrupt:
        print("\nExiting...")
        sys.exit(0)

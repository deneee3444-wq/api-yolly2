"""
================================================================================
                    TEMP MAIL MODÜLÜ (temp2.py - tempmailo.co)
   GELİŞTİRİCİ VE YAPAY ZEKA (AI) İÇİN KESİN SÖZLEŞME VE KURALLAR PROTOKOLÜ
================================================================================

[BU DOSYANIN AMACI]:
Bu dosya, CreativeLabs ana servislerindeki (service-frontier.py, service.py vb.)
geçici e-posta mantığını tamamen izole etmek için oluşturulmuştur.
İleride temp mail sağlayıcısını (API) değiştirmek istediğinizde ANA SERVİS KODLARINA
KESİNLİKLE DOKUNMAYACAKSINIZ. YALNIZCA BU DOSYAYI EDİTLEYECEKSİNİZ.

--------------------------------------------------------------------------------
[ANA SERVİS BU DOSYAYI NASIL KULLANIYOR? - ÇAĞRI AKIŞI]:
Ana servis içerisindeki `create_myedit_account()` fonksiyonu aynen şöyle çalışır:

    temp_mail = TempMailClient()
    email = temp_mail.get_email()
    # CyberLink signup(email, password) çağrılır...
    activation_url = temp_mail.wait_for_activation_link(timeout=60)
    activate_account(activation_url)  # Bu fonksiyon gelen URL'ye GET isteği atar!

--------------------------------------------------------------------------------
[YAPAY ZEKA / GELİŞTİRİCİ SÖZLEŞMESİ (FUNCTION RETURN CONTRACTS)]:
Yeni bir API entegre ettiğinizde aşağıdaki metotların isimleri, parametreleri
ve DÖNDÜRDÜKLERİ VERİ FORMATI BİREBİR AYNI KALMALIR:

1. `get_email(self, length=10, domain=None, ...) -> str`
   - DÖNÜŞ DEĞERİ: Sadece string e-posta adresi (örn: "decentsea48@fastmailo.xyz")
   - DİKKAT: Sözlük, tuple veya nesne DÖNMEMELİDİR. Sadece e-posta `str` dönmelidir.
   - ÖZNİTELİKLER: `self.email = email` ve `self.address = email` olarak atanmalıdır.
   - DOMAİN ZORUNLULUĞU: Gelen adres `WHITELIST_DOMAINS[0]` (veya seçilen domain)
     değilse, doğru domain gelene kadar `/create/change/` ile günceller veya tekrar dener.
   - KONSOL LOGU: `print(f"[Temp Mail] Olusturuldu: {self.email}")` basmalıdır.

2. `wait_for_activation_link(self, timeout=60, interval=3) -> str`
   - DÖNÜŞ DEĞERİ: CyberLink aktivasyon URL'si (`str`)
   - HATA DURUMU: Süre aşılırsa `raise TimeoutError("Aktivasyon maili gelmedi!")`

3. `wait_for_code(self, timeout=60, interval=3) -> str`
   - DÖNÜŞ DEĞERİ: Doğrulama kodu veya auth token (`str`)
   - HATA DURUMU: Süre aşılırsa `raise TimeoutError("Doğrulama kodu gelmedi!")`

4. DIŞARI AKTARILAN ZORUNLU SABİT VE ALIAS'LAR:
   - `WHITELIST_DOMAINS`: list
   - `POLL_COMPONENTS`: list
   - `generate_random_username(length=10) -> str`
   - `generate_random_name(length=10) -> str`
   - `TEMP_MAIL_PROXY_MODE`: int (1 = aktif, 0 = pasif)
   - `TEMP_MAIL_PROXY_CONFIG`: dict (proxy ayarları)
   - `apply_temp_mail_proxy(session)`: fonk
   - `PoofyMailClient = TempMailClient`: alias (eski servislerle uyumluluk için)

================================================================================
"""

import re
import time
import random
import string
import urllib.parse
from typing import Optional, Union, List, Dict, Any
import requests

# ==============================================================================
# DOMAIN VE YARDIMCI SABİTLER
# ==============================================================================
WHITELIST_DOMAINS = [
    "fastmailo.xyz",
    "hotmailo.org",
    "smallmailo.my",
    "qmailo.org",
    "nicemailo.com",
    "postmailo.co",
]

POLL_COMPONENTS = []


def generate_random_username(length: int = 10) -> str:
    """Belirtilen uzunlukta harf ve rakamlardan oluşan rastgele bir kullanıcı adı üretir."""
    chars = string.ascii_lowercase + string.digits
    first = random.choice(string.ascii_lowercase)
    if length <= 1:
        return first
    return first + "".join(random.choices(chars, k=length - 1))


def generate_random_name(length: int = 10) -> str:
    """Rastgele kullanıcı adı üretir (örn: u_7a8b9c)."""
    chars = string.ascii_lowercase + string.digits
    rand_suffix = "".join(random.choices(chars, k=length))
    return f"u_{rand_suffix}"


# ==============================================================================
# TEMP MAIL PROXY AYARLARI (Render.com 403 / Rate Limit / Captcha Engeli İçin)
# ==============================================================================
TEMP_MAIL_PROXY_MODE = 1

TEMP_MAIL_PROXY_CONFIG = {
    "http": "http://uyvnbarw-rotate:hk5g6mfxwz44@p.webshare.io:80",
    "https": "http://uyvnbarw-rotate:hk5g6mfxwz44@p.webshare.io:80",
}


def apply_temp_mail_proxy(session: requests.Session):
    """Sadece TempMailClient oturumuna proxy uygular."""
    if TEMP_MAIL_PROXY_MODE == 1 and TEMP_MAIL_PROXY_CONFIG:
        session.proxies.update(TEMP_MAIL_PROXY_CONFIG)


PROXY_MODE = TEMP_MAIL_PROXY_MODE
PROXY_CONFIG = TEMP_MAIL_PROXY_CONFIG


# ==============================================================================
# ANA GEÇİCİ E-POSTA İSTEMCİSİ (tempmailo.co)
# ==============================================================================
class TempMailClient:
    """tempmailo.co API Entegrasyonu"""

    BASE_URL = "https://tempmailo.co"

    def __init__(
        self,
        domain: Optional[str] = None,
        api_key: Optional[str] = None,
        proxy_mode: int = PROXY_MODE,
        proxy_config: Optional[dict] = None,
    ):
        if domain:
            self.domain = domain.lstrip("@")
        elif WHITELIST_DOMAINS:
            self.domain = WHITELIST_DOMAINS[0]
        else:
            self.domain = "fastmailo.xyz"

        self.box = None
        self.email = None
        self.address = None
        self.token = None
        self.last_seq = 0
        self.session = requests.Session()
        self.session.headers.update({
            "accept": "application/json",
            "accept-encoding": "gzip, deflate",
            "accept-language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
            "cache-control": "no-cache",
            "origin": self.BASE_URL,
            "pragma": "no-cache",
            "referer": f"{self.BASE_URL}/",
            "user-agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/158.0.0.0 Safari/537.36"
            ),
            "x-lang": "us",
            "x-requested-with": "XMLHttpRequest",
            "x-theme": "new",
        })
        if proxy_mode == 1:
            cfg = proxy_config if proxy_config is not None else TEMP_MAIL_PROXY_CONFIG
            if cfg:
                self.session.proxies.update(cfg)
            else:
                apply_temp_mail_proxy(self.session)
        self._seen_ids = set()
        self._messages_cache: Dict[str, Dict[str, Any]] = {}

    def _api_headers(self) -> Dict[str, str]:
        return {
            "accept": "application/json",
            "content-type": "application/x-www-form-urlencoded;charset=UTF-8",
            "origin": self.BASE_URL,
            "referer": f"{self.BASE_URL}/",
            "x-lang": "us",
            "x-requested-with": "XMLHttpRequest",
            "x-theme": "new",
        }

    def _ensure_session(self) -> None:
        """Ana sayfadan __Host-cursor ve __Host-turnback çerezlerini alır."""
        if "__Host-cursor" not in self.session.cookies:
            self.session.get(f"{self.BASE_URL}/", timeout=15)

    def get_available_domains(self) -> List[str]:
        """Kullanılabilir domain listesini döner."""
        return list(WHITELIST_DOMAINS)

    def get_email(
        self,
        length: Optional[int] = 10,
        domain: Optional[str] = None,
        local_part: Optional[Union[str, int]] = None,
    ) -> str:
        """
        Yeni bir geçici e-posta adresi üretir ve 'email@domain.com' string döner.
        İstenen domain gelene kadar /create/change/ veya tekrar istek ile ayarlar.
        """
        if domain:
            self.domain = domain.lstrip("@")
        elif not self.domain and WHITELIST_DOMAINS:
            self.domain = WHITELIST_DOMAINS[0]

        target_domain = (self.domain or WHITELIST_DOMAINS[0]).lstrip("@")
        target_suffix = "@" + target_domain

        while True:
            try:
                self._ensure_session()
                payload = {"fresh": 1} if self.email else {}
                resp = self.session.post(
                    f"{self.BASE_URL}/create/email/",
                    headers=self._api_headers(),
                    data=payload,
                    timeout=15,
                )
                if resp.status_code == 200:
                    res_json = resp.json()
                    if res_json.get("need-check"):
                        print(f"[Temp Mail] get_email uyarisi: Captcha gerekli ({res_json.get('error-codes')})")
                        self.session.close()
                        self.session.cookies.clear()
                        time.sleep(2)
                        continue

                    data = res_json.get("data") or {}
                    email = data.get("email", "")
                    if not email:
                        time.sleep(1)
                        continue

                    self.box = data
                    self.token = data.get("token")

                    desired_local = str(local_part).strip().lower() if local_part is not None else None
                    needs_change = (not email.endswith(target_suffix)) or (
                        desired_local is not None and email.split("@")[0].lower() != desired_local
                    )

                    if needs_change:
                        new_local = desired_local or email.split("@")[0] or generate_random_username(length or 10)
                        ch_resp = self.session.post(
                            f"{self.BASE_URL}/create/change/",
                            headers=self._api_headers(),
                            data={"email": new_local, "domain": target_domain},
                            timeout=15,
                        )
                        if ch_resp.status_code == 200:
                            ch_json = ch_resp.json()
                            if ch_json.get("data") and ch_json["data"].get("email"):
                                email = ch_json["data"]["email"]
                                self.box = ch_json["data"]
                            else:
                                inb_resp = self.session.post(
                                    f"{self.BASE_URL}/create/inbox/",
                                    headers=self._api_headers(),
                                    data={},
                                    timeout=15,
                                )
                                if inb_resp.status_code == 200:
                                    inb_data = inb_resp.json().get("data") or {}
                                    if inb_data.get("email"):
                                        email = inb_data["email"]
                                        self.box = inb_data

                    if email.endswith(target_suffix):
                        self.email = email
                        self.address = email
                        self.last_seq = 0
                        self._seen_ids.clear()
                        self._messages_cache.clear()
                        print(f"[Temp Mail] Olusturuldu: {self.email}")
                        return self.email
                time.sleep(0.5)
            except Exception as e:
                print(f"[Temp Mail] get_email uyarisi: {e}")
                time.sleep(1)

    def get_messages(self) -> List[Dict[str, Any]]:
        """Gelen kutusundaki mesajları listeler."""
        if not self.email:
            return []
        res = self.session.post(
            f"{self.BASE_URL}/create/inbox/",
            headers=self._api_headers(),
            data={},
            timeout=15,
        )
        if res.status_code == 200:
            res_json = res.json()
            data = res_json.get("data") or {}
            messages = data.get("inbox", [])
            if isinstance(messages, list):
                for msg in messages:
                    msg_id = msg.get("id")
                    if msg_id is not None:
                        self._messages_cache[str(msg_id)] = msg
                self.last_seq = len(messages)
                return messages
        return []

    def get_message_detail(self, message_id: Union[str, int]) -> Dict[str, Any]:
        """Belirtilen mesajın detaylarını getirir."""
        if not self.email:
            return {}
        key = str(message_id)
        msg_data = self._messages_cache.get(key)
        if not msg_data:
            self.get_messages()
            msg_data = self._messages_cache.get(key)
        if not msg_data:
            return {}

        detail = dict(msg_data)
        raw_content = detail.get("raw") or detail.get("html") or ""
        plain_content = detail.get("plain") or detail.get("text") or ""

        if "html" not in detail:
            detail["html"] = raw_content
        if "body_html" not in detail:
            detail["body_html"] = raw_content
        if "text" not in detail:
            detail["text"] = plain_content
        if "body_text" not in detail:
            detail["body_text"] = plain_content
        return detail

    def _extract_activation_link(self, text: str) -> Optional[str]:
        """CyberLink aktivasyon bağlantısını metin / HTML içerisinden ayıklar."""
        if not text:
            return None

        matches = re.findall(
            r'href=[\'"](https?://[^\'"]*account-activate[^\'"]*)[\'"]',
            text,
            re.IGNORECASE,
        )

        if not matches:
            matches = re.findall(
                r'(https?://[^\s\'"<>]*account-activate[^\s\'"<>]*)',
                text,
                re.IGNORECASE,
            )

        if matches:
            link = matches[0].replace("&amp;", "&").rstrip("\"'")
            if "traceLink=" in link:
                parsed = urllib.parse.urlparse(link)
                qs = urllib.parse.parse_qs(parsed.query)
                if "traceLink" in qs and qs["traceLink"]:
                    return qs["traceLink"][0]
            return link

        pattern_trace = r'https?://membership\.cyberlink\.com/prog/event/autoedm/trace_mem\.jsp\?[^\s"\'<>]+'
        trace_links = re.findall(pattern_trace, text)
        for link in trace_links:
            link = link.replace("&amp;", "&").rstrip("\"'")
            if "traceLink=" in link:
                parsed = urllib.parse.urlparse(link)
                qs = urllib.parse.parse_qs(parsed.query)
                if "traceLink" in qs and qs["traceLink"]:
                    return qs["traceLink"][0]
            if any(k in link for k in ["account-activate", "Activate", "active-member"]):
                return link

        return None

    def _extract_code(self, text: str, detail_code: Optional[str] = None) -> Optional[str]:
        """Doğrulama kodunu (auth token veya sayısal OTP) ayıklar."""
        if not text:
            return None
        auth_match = re.search(r"auth(?:%3D|=)([a-f0-9]{32,64})", text, re.I)
        if auth_match:
            return auth_match.group(1)
        otp_match = re.search(r"\b(\d{6})\b", text)
        if otp_match:
            return otp_match.group(1)
        codes = re.findall(r"\b\d{4,8}\b", text)
        return codes[0] if codes else None

    def wait_for_message(self, timeout: int = 60, interval: int = 3) -> Dict[str, Any]:
        """Herhangi bir yeni mesaj gelene kadar bekler ve mesaj detayını döner."""
        print(f"[Temp Mail] Gelen kutusu sorgulanıyor ({self.email})...")
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                messages = self.get_messages()
                for msg in messages:
                    msg_id = msg.get("id")
                    if msg_id is not None and str(msg_id) not in self._seen_ids:
                        self._seen_ids.add(str(msg_id))
                        detail = self.get_message_detail(msg_id)
                        return detail or msg
            except Exception as e:
                print(f"[Temp Mail] Poll uyarısı: {e}")
            time.sleep(interval)
        raise TimeoutError("Mesaj gelmedi!")

    def wait_for_activation_link(self, timeout: int = 60, interval: int = 3) -> str:
        """
        CyberLink aktivasyon e-postasını bekler ve aktivasyon linki string URL döner.
        Ana servis bu linki alıp 'activate_account(activation_url)' fonksiyonuna iletir.
        """
        print(f"[Temp Mail] Gelen kutusu sorgulanıyor ({self.email})...")
        deadline = time.time() + timeout

        while time.time() < deadline:
            try:
                messages = self.get_messages()
                for msg in messages:
                    msg_id = msg.get("id")
                    if msg_id is not None and str(msg_id) not in self._seen_ids:
                        self._seen_ids.add(str(msg_id))
                        print(f"[+] Yeni mail alındı! ID: {msg_id}")
                        detail = self.get_message_detail(msg_id)
                        if detail:
                            html_content = detail.get("html") or detail.get("body_html") or ""
                            text_content = detail.get("text") or detail.get("body_text") or ""
                            content = html_content + "\n" + text_content
                            link = self._extract_activation_link(content)
                            if link:
                                print(f"  -> Aktivasyon linki bulundu: {link[:80]}...")
                                return link
            except Exception as e:
                print(f"[Temp Mail] Poll uyarısı: {e}")

            time.sleep(interval)

        raise TimeoutError("Aktivasyon maili gelmedi!")

    def wait_for_code(self, timeout: int = 60, interval: int = 3) -> str:
        """
        CyberLink doğrulama kodunu (auth token veya 6 haneli OTP) bekler ve string döner.
        """
        print(f"[Temp Mail] Kod bekleniyor ({self.email})...")
        deadline = time.time() + timeout

        while time.time() < deadline:
            try:
                messages = self.get_messages()
                for msg in messages:
                    msg_id = msg.get("id")
                    if msg_id is not None and str(msg_id) not in self._seen_ids:
                        self._seen_ids.add(str(msg_id))
                        print(f"[+] Yeni mail alındı! ID: {msg_id}")
                        detail = self.get_message_detail(msg_id)
                        if detail:
                            html_content = detail.get("html") or detail.get("body_html") or ""
                            text_content = detail.get("text") or detail.get("body_text") or ""
                            content = html_content + "\n" + text_content
                            code = self._extract_code(content)
                            if code:
                                print(f"[+] Doğrulama kodu bulundu: {code}")
                                return code
            except Exception as e:
                print(f"[Temp Mail] Poll uyarısı: {e}")

            time.sleep(interval)

        raise TimeoutError("Doğrulama kodu gelmedi!")


# Geriye dönük uyumluluk ve alternatif kullanım için alias:
PoofyMailClient = TempMailClient


if __name__ == "__main__":
    client = TempMailClient()
    email = client.get_email()
    print("=" * 60)
    print(f"Test Üretilen E-posta: {email}")
    print("=" * 60)

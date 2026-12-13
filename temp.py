"""
================================================================================
                    TEMP MAIL MODÜLÜ (temp_2.py)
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
ve DÖNDÜRDÜKLERİ VERİ FORMATI BİREBİR AYNI KALMALIDIR:

1. `get_email(self, length=10, domain=None, ...) -> str`
   - DÖNÜŞ DEĞERİ: Sadece string e-posta adresi (örn: "user+tag@outlook.com")
   - DİKKAT: Sözlük, tuple veya nesne DÖNMEMELİDİR. Sadece e-posta `str` dönmelidir.
   - ÖZNİTELİKLER: `self.email = email` ve `self.address = email` olarak atanmalıdır.
   - KONSOL LOGU: `print(f"[Temp Mail] Olusturuldu: {self.email}")` basmalıdır.

2. `wait_for_activation_link(self, timeout=60, interval=3) -> str`
   - DÖNÜŞ DEĞERİ: CyberLink aktivasyon URL'si (`str`)
     (örn: "https://membership.cyberlink.com/prog/event/autoedm/trace_mem.jsp?..."
      veya "https://membership.cyberlink.com/prog/member/account-activate.do?...")
   - DİKKAT: Ana servis `activate_account(activation_url)` satırında bu dönen string
     URL'ye `requests.get(activation_url)` atar ve 200 HTTP kodu bekler.
     Dolayısıyla dönen şey tıklanabilir tam bir HTTP/HTTPS aktivasyon linki olmalıdır!
   - HATA DURUMU: Süre aşılırsa `raise TimeoutError("Aktivasyon maili gelmedi!")`

3. `wait_for_code(self, timeout=60, interval=3) -> str`
   - DÖNÜŞ DEĞERİ: Doğrulama kodu veya auth token (`str`)
     (örn: "7b7db8170a331a9fa78d31f2a008411ae1528239961e9f6b0a8639497eb4dc84" veya "123456")
   - HATA DURUMU: Süre aşılırsa `raise TimeoutError("Dogrulama kodu gelmedi!")`

4. DIŞARI AKTARILAN ZORUNLU SABİT VE ALIAS'LAR:
   - `WHITELIST_DOMAINS`: list, örn: `["outlook.com", "hotmail.com"]`
   - `POLL_COMPONENTS`: list, örn: `[]`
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
# DOMAIN VE YARDIMCI SABİTLER (Temp.tf)
# ==============================================================================
# Bir uzantı banlanırsa veya istemiyorsanız başına '#' koyabilirsiniz.
WHITELIST_DOMAINS = [
    #"gmail.com",
    "outlook.com",
    "hotmail.com",
    #"high.edu.pl",
]

POLL_COMPONENTS = []

# ==============================================================================
# DOMAİN SEÇİM MODU (RASTGELE / İLK ELEMAN)
# ==============================================================================
# RANDOM_DOMAIN:
#   1 -> Whitelist içerisindeki aktif domainlerden RASTGELE birini seçer.
#   0 -> Whitelist içerisindeki İLK aktif domaini ([0]) seçer.
RANDOM_DOMAIN = 1

# ==============================================================================
# SÖZDİZİMİ (DOT & PLUS) AYARLARI
# ==============================================================================
# USE_DOT:
#   1 -> Gmail için nokta hilesi açık (Örn: user.name@gmail.com - Plus'sız ham görünüm).
#   0 -> Nokta hilesi kapalı.
USE_DOT = 0

# USE_PLUS:
#   1 -> Artı uzantısı açık (Örn: user+tag@...).
#   0 -> Artı uzantısı kapalı (Ham dot'lu Gmail veya düz Edu mail için).
#   *NOT: Outlook ve Hotmail dot desteklemediğinden servis otomatik artı (+) gerektirir.
USE_PLUS = 1


def generate_random_username(length: int = 10) -> str:
    """Belirtilen uzunlukta harf ve rakamlardan oluşan rastgele bir kullanıcı adı üretir."""
    chars = string.ascii_lowercase + string.digits
    return "".join(random.choices(chars, k=length))


def generate_random_name(length: int = 10) -> str:
    """Rastgele kullanıcı adı üretir (örn: u_7a8b9c)."""
    chars = string.ascii_lowercase + string.digits
    rand_suffix = "".join(random.choices(chars, k=length))
    return f"u_{rand_suffix}"


# ==============================================================================
# TEMP MAIL PROXY AYARLARI
# ==============================================================================
# TEMP_MAIL_PROXY_MODE:
#   1 -> Webshare proxy üzerinden istek atılır (hız & IP rate limit koruması).
#   0 -> Proxy devre dışı kalır, doğrudan yerel/sunucu IP'si üzerinden bağlanır.
TEMP_MAIL_PROXY_MODE = 0

TEMP_MAIL_PROXY_CONFIG = {
    "http": "http://nrrbciri-rotate:5cauzsujeluf@p.webshare.io:80",
    "https": "http://nrrbciri-rotate:5cauzsujeluf@p.webshare.io:80",
}


def apply_temp_mail_proxy(session: requests.Session):
    """Sadece TempMailClient oturumuna proxy uygular."""
    if TEMP_MAIL_PROXY_MODE == 1 and TEMP_MAIL_PROXY_CONFIG:
        session.proxies.update(TEMP_MAIL_PROXY_CONFIG)


PROXY_MODE = TEMP_MAIL_PROXY_MODE
PROXY_CONFIG = TEMP_MAIL_PROXY_CONFIG


# ==============================================================================
# ANA GEÇİCİ E-POSTA İSTEMCİSİ (https://temp.tf/)
# ==============================================================================
class TempMailClient:
    """Temp.tf (https://temp.tf/) API Entegrasyonu"""

    BASE_URL = "https://temp.tf"

    def __init__(
        self,
        domain: Optional[str] = None,
        api_key: Optional[str] = None,
        proxy_mode: int = PROXY_MODE,
        proxy_config: Optional[dict] = None,
        random_domain: int = RANDOM_DOMAIN,
        use_dot: int = USE_DOT,
        use_plus: int = USE_PLUS,
    ):
        self.domain = domain
        self.random_domain = random_domain
        self.use_dot = use_dot
        self.use_plus = use_plus

        self.box = None
        self.email = None
        self.address = None
        self.token = None
        self.last_seq = 0
        self._seen_ids = set()

        self.proxy_mode = proxy_mode
        self.proxy_config = proxy_config if proxy_config is not None else PROXY_CONFIG

        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate",
            "Referer": f"{self.BASE_URL}/",
            "Origin": self.BASE_URL,
        })

        if self.proxy_mode == TEMP_MAIL_PROXY_MODE and self.proxy_config == TEMP_MAIL_PROXY_CONFIG:
            apply_temp_mail_proxy(self.session)
        elif self.proxy_mode == 1 and self.proxy_config:
            self.session.proxies.update(self.proxy_config)

    def get_available_domains(self) -> List[str]:
        """Kullanılabilir domain listesini döner."""
        return list(WHITELIST_DOMAINS)

    def get_email(
        self,
        length: Optional[int] = 10,
        domain: Optional[str] = None,
        local_part: Optional[Union[str, int]] = None,
        use_dot: Optional[int] = None,
        use_plus: Optional[int] = None,
    ) -> str:
        """
        Yeni bir geçici e-posta adresi üretir ve 'email@domain.com' string döner.
        """
        target_domain = domain or self.domain
        if not target_domain:
            if self.random_domain and WHITELIST_DOMAINS:
                target_domain = random.choice(WHITELIST_DOMAINS)
            else:
                target_domain = WHITELIST_DOMAINS[0] if WHITELIST_DOMAINS else "gmail.com"

        dot = self.use_dot if use_dot is None else use_dot
        plus = self.use_plus if use_plus is None else use_plus

        clean_domain = target_domain.strip().lstrip("@").lower()
        api_provider = clean_domain.replace(".com", "")

        # Outlook ve Hotmail için servis kuralı: Dot desteklenmez, Plus zorunludur.
        if api_provider in ("outlook", "hotmail") and not plus:
            plus = 1

        # Hiçbiri seçilmediyse (ve edu değilse) en az biri 1 olmalıdır.
        if api_provider != "high.edu.pl" and not dot and not plus:
            plus = 1

        url = f"{self.BASE_URL}/api/account"
        params = {
            "providers": api_provider,
            "dot": "1" if dot else "0",
            "plus": "1" if plus else "0",
        }

        while True:
            try:
                resp = self.session.get(url, params=params, timeout=15)
                if resp.status_code == 429:
                    print("[Temp Mail] get_email uyarisi: HTTP 429 Too Many Requests (Rate limit).")
                    if self.proxy_mode == 1 and self.proxy_config:
                        self.session.close()
                        self.session.proxies.update(self.proxy_config)
                    time.sleep(1.5)
                    continue

                if resp.status_code == 200:
                    data = resp.json()
                    address = data.get("email")
                    if address:
                        email = address.strip().lower()
                        self.email = email
                        self.address = email
                        self.domain = clean_domain
                        self.last_seq = 0
                        self._seen_ids.clear()
                        print(f"[Temp Mail] Olusturuldu: {self.email}")
                        return self.email
                    else:
                        err = data.get("error", "Bilinmeyen hata")
                        print(f"[Temp Mail] get_email uyarisi: {err}")
                else:
                    print(f"[Temp Mail] get_email HTTP {resp.status_code}")

                time.sleep(0.5)
            except Exception as e:
                print(f"[Temp Mail] get_email uyarisi: {e}")
                time.sleep(1)

    def get_messages(self, email: Optional[str] = None, wait: bool = False) -> List[Dict[str, Any]]:
        """Gelen kutusundaki mesajları listeler."""
        target_email = email or self.email or self.address
        if not target_email:
            return []

        url = f"{self.BASE_URL}/api/check"
        payload = {
            "email": target_email,
            "wait": wait,
        }

        try:
            resp = self.session.post(url, json=payload, timeout=25 if wait else 15)
            if resp.status_code == 429:
                print("[Temp Mail] Mesaj sorgulama rate limit (HTTP 429).")
                return []
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, dict):
                return data.get("data", [])
            if isinstance(data, list):
                return data
            return []
        except Exception as e:
            print(f"[Temp Mail] Mesaj sorgu hatasi: {e}")
            return []

    def get_message_detail(self, message_id: str, email: Optional[str] = None) -> Dict[str, Any]:
        """Belirtilen mesajın detaylarını getirir."""
        if not (email or self.email or self.address):
            return {}
        for msg in self.get_messages(email=email):
            if str(msg.get("id")) == str(message_id):
                body = msg.get("body") or ""
                if body and "body_html" not in msg:
                    msg["body_html"] = body
                if body and "body_text" not in msg:
                    msg["body_text"] = body
                return msg
        return {}

    def get_attachment(self, message_id: str, attachment_id: str, email: Optional[str] = None) -> Optional[bytes]:
        """Belirtilen e-posta ekini (attachment) indirir."""
        target_email = email or self.email or self.address
        if not target_email:
            return None

        url = f"{self.BASE_URL}/api/attachment"
        params = {
            "email": target_email,
            "messageId": str(message_id),
            "attachmentId": str(attachment_id),
        }
        try:
            resp = self.session.get(url, params=params, timeout=20)
            if resp.ok:
                return resp.content
        except Exception as e:
            print(f"[Temp Mail] Ek indirme hatasi: {e}")
        return None

    def _extract_activation_link(self, text: str) -> Optional[str]:
        """CyberLink aktivasyon bağlantısını metin / HTML içerisinden ayıklar."""
        if not text:
            return None

        # 1. Doğrudan 'account-activate' içeren href linkini yakala
        matches = re.findall(
            r'href=[\'"](https?://[^\'"]*account-activate[^\'"]*)[\'"]',
            text,
            re.IGNORECASE,
        )

        # 2. Alternatif: metin içinde veya html içinde account-activate
        if not matches:
            matches = re.findall(
                r'(https?://[^\s\'"<>]*account-activate[^\s\'"<>]*)',
                text,
                re.IGNORECASE,
            )

        if matches:
            link = matches[0].replace("&amp;", "&").rstrip("\"'")
            # Eğer traceLink sarmalayıcısı ise içindeki asıl aktivasyon linkini çöz
            if "traceLink=" in link:
                parsed = urllib.parse.urlparse(link)
                qs = urllib.parse.parse_qs(parsed.query)
                if "traceLink" in qs and qs["traceLink"]:
                    return qs["traceLink"][0]
            return link

        # 3. CyberLink trace_mem bağlantısı kontrolü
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

        # 4. Genel activate / confirm / verify / token / signup linkleri
        general_links = re.findall(
            r'https?://[^\s"\'<>]+(?:activate|confirm|verify|token|signup)[^\s"\'<>]*',
            text,
            re.IGNORECASE,
        )
        for link in general_links:
            cleaned = link.replace("&amp;", "&").rstrip("\"'.,")
            if "temp.tf" not in cleaned:
                return cleaned

        return None

    def _extract_code(self, text: str, detail_code: Optional[str] = None) -> Optional[str]:
        """Doğrulama kodunu (auth token veya sayısal OTP) ayıklar."""
        if detail_code:
            return str(detail_code).strip()
        if not text:
            return None
        # 1. Auth token (CyberLink aktivasyon kodu / hash)
        auth_match = re.search(r"auth(?:%3D|=)([a-f0-9]{32,64})", text, re.I)
        if auth_match:
            return auth_match.group(1)
        # 2. Sayısal OTP kodu (6 haneli)
        otp_match = re.search(r"\b(\d{6})\b", text)
        if otp_match:
            return otp_match.group(1)
        # 3. Genel 4-8 haneli kod
        codes = re.findall(r"\b\d{4,8}\b", text)
        return codes[0] if codes else None

    def _extract_msg_content(self, msg: Dict[str, Any]) -> str:
        """Mesaj objesinden HTML/metin içeriğini birleştirerek döner."""
        body = msg.get("body") or ""
        html_content = msg.get("html") or msg.get("body_html") or ""
        text_content = msg.get("text") or msg.get("body_text") or ""
        return "\n".join(part for part in (body, html_content, text_content) if part)

    def wait_for_message(self, timeout: int = 60, interval: int = 3, email: Optional[str] = None) -> Dict[str, Any]:
        """Herhangi bir yeni mesaj gelene kadar bekler ve mesaj detayını döner."""
        target = email or self.email or self.address
        print(f"[Temp Mail] Gelen kutusu sorgulanıyor ({target})...")
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                messages = self.get_messages(email=target, wait=False)
                for msg in messages:
                    msg_id = msg.get("id")
                    if msg_id is not None and str(msg_id) not in self._seen_ids:
                        self._seen_ids.add(str(msg_id))
                        body = msg.get("body") or ""
                        if body and "body_html" not in msg:
                            msg["body_html"] = body
                        if body and "body_text" not in msg:
                            msg["body_text"] = body
                        return msg
            except Exception as e:
                print(f"[Temp Mail] Poll uyarısı: {e}")
            time.sleep(interval)
        raise TimeoutError("Mesaj gelmedi!")

    def wait_for_activation_link(self, timeout: int = 60, interval: int = 3, email: Optional[str] = None) -> str:
        """
        CyberLink aktivasyon e-postasını bekler ve aktivasyon linki string URL döner.
        Ana servis bu linki alıp 'activate_account(activation_url)' fonksiyonuna iletir.
        """
        target = email or self.email or self.address
        print(f"[Temp Mail] Gelen kutusu sorgulanıyor ({target})...")
        deadline = time.time() + timeout

        while time.time() < deadline:
            try:
                messages = self.get_messages(email=target, wait=False)
                for msg in messages:
                    msg_id = msg.get("id")
                    if msg_id is not None and str(msg_id) not in self._seen_ids:
                        self._seen_ids.add(str(msg_id))
                        print(f"[+] Yeni mail alındı! ID: {msg_id}")
                        content = self._extract_msg_content(msg)
                        link = self._extract_activation_link(content)
                        if link:
                            print(f"  -> Aktivasyon linki bulundu: {link[:80]}...")
                            return link
            except Exception as e:
                print(f"[Temp Mail] Poll uyarısı: {e}")

            time.sleep(interval)

        raise TimeoutError("Aktivasyon maili gelmedi!")

    def wait_for_code(self, timeout: int = 60, interval: int = 3, email: Optional[str] = None) -> str:
        """
        CyberLink doğrulama kodunu (auth token veya 6 haneli OTP) bekler ve string döner.
        """
        target = email or self.email or self.address
        print(f"[Temp Mail] Kod bekleniyor ({target})...")
        deadline = time.time() + timeout

        while time.time() < deadline:
            try:
                messages = self.get_messages(email=target, wait=False)
                for msg in messages:
                    msg_id = msg.get("id")
                    if msg_id is not None and str(msg_id) not in self._seen_ids:
                        self._seen_ids.add(str(msg_id))
                        print(f"[+] Yeni mail alındı! ID: {msg_id}")
                        content = f"{msg.get('subject', '')}\n{self._extract_msg_content(msg)}"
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

# Manga Asistent — Telegram bot

Manga uslubidagi, o'zbek tilida gaplashadigan shaxsiy kunlik hayot murabbiyi.
Claude (`claude-opus-5`) asosida ishlaydi va `manga-asistent` skill'ining
xulq-atvorini Telegram'ga olib chiqadi.

## Nima qila oladi

| Funksiya | Qanday |
|---|---|
| Kunning 3 ta ustuvor vazifasi | `/reja`, yoki oddiy yozib |
| Vazifani bajarildi deb belgilash | "birinchisini tugatdim" |
| Uyqu, kayfiyat, stress kuzatuvi | "6 soat uxladim, kayfiyat 7" |
| Zararli odat seriyasi (streak) | "bugun telefonga kam qaradim" |
| Aniq vaqtga eslatma | "14:00 da eslat" |
| Avtomatik kunlik eslatmalar | ertalab / nonushta / tushlik / kechki / kun yakuni |
| Naqsh izlash | "so'nggi bir haftada qanday o'tdi?" |
| Kun yakuni | `/yakun` |

Barcha ma'lumot `data.json` faylida saqlanadi — server, ma'lumotlar bazasi
yoki tashqi xizmat kerak emas.

## O'rnatish

**Linux / macOS:**

```bash
git clone https://github.com/Alistrateg/habits_ai
cd habits_ai
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

**Windows (PowerShell):**

```powershell
git clone https://github.com/Alistrateg/habits_ai
cd habits_ai
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Keyin `.env` faylini bloknotda ochib to'ldiring.

### `.env` ni to'ldirish

| O'zgaruvchi | Qayerdan olinadi |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Telegram'da [@BotFather](https://t.me/BotFather) → `/newbot` |
| `ANTHROPIC_API_KEY` | https://console.anthropic.com → API Keys |
| `ALLOWED_USER_IDS` | O'z Telegram ID'ingiz ([@userinfobot](https://t.me/userinfobot)) |

> ⚠️ `ALLOWED_USER_IDS` bo'sh qolsa bot **hamma uchun ochiq** bo'ladi va har bir
> begona xabar sizning API hisobingizdan pul yechadi. Doim to'ldiring.

Qolgan sozlamalar ixtiyoriy — standart qiymatlar `.env.example` da.

## Ishga tushirish

```bash
python -m bot.main
```

Terminalda quyidagicha chiqishi kerak:

```
Bot ishga tushdi: @sizning_botingiz (id=...)
Model: claude-sonnet-5, effort: low
Eslatmalar rejalashtiruvchisi ishga tushdi
```

Endi Telegram'da botga `/start` yozing. U ismini va ohangini so'raydi — bir marta
javob bersangiz, keyin doim shunday gapiradi.

> ⚠️ **Terminalni yopmang.** Bot — doim ishlab turishi kerak bo'lgan dastur.
> Terminal yopilsa yoki kompyuter o'chsa, bot to'xtaydi va eslatmalar kelmaydi.
> To'xtatish uchun `Ctrl+C`.

### Muammolarni bartaraf qilish

| Belgi | Sabab |
|---|---|
| `/start` ga javob yo'q | Bot ishlamayapti — `python -m bot.main` ishga tushiring |
| "texnik nosozlik" javobi | Anthropic hisobida kredit yo'q, yoki API kalit noto'g'ri |
| Bot boshqa odamga javob beradi | `ALLOWED_USER_IDS` to'ldirilmagan |
| Eslatmalar kelmaydi | Bot to'xtagan, yoki `/jim` bosilgan, yoki vaqt mintaqasi noto'g'ri |
| `TELEGRAM_BOT_TOKEN ... to'ldirilmagan` | `.env` fayli yo'q yoki bo'sh |

### Docker bilan (ixtiyoriy)

```bash
docker compose up -d          # ishga tushirish
docker compose logs -f        # loglarni ko'rish
docker compose down           # to'xtatish
```

Ma'lumotlar `bot-data` volume'ida saqlanadi — konteyner o'chsa ham yo'qolmaydi.

### Doimiy ishlatish (Linux, systemd)

```ini
# /etc/systemd/system/manga-asistent.service
[Unit]
Description=Manga Asistent Telegram bot
After=network-online.target

[Service]
WorkingDirectory=/opt/habits_ai
ExecStart=/opt/habits_ai/.venv/bin/python -m bot.main
Restart=always
RestartSec=10
User=habits

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now manga-asistent
journalctl -u manga-asistent -f
```

## Buyruqlar

| Buyruq | Vazifasi |
|---|---|
| `/start` | Boshlash va sozlash |
| `/reja` | Bugungi 3 ta vazifani belgilash |
| `/yakun` | Kun yakuni |
| `/holat` | Bugungi holat (API'siz, tez) |
| `/sozlama` | Sozlamalarni ko'rish |
| `/eslatmalar` | Kutilayotgan eslatmalar |
| `/jim` · `/gapir` | Kunlik eslatmalarni o'chirish / yoqish |
| `/tozala` | Suhbat tarixini tozalash (ma'lumot saqlanadi) |
| `/yordam` | Yordam |

Sozlamalarni oddiy tilda ham o'zgartirsa bo'ladi:
*"ertalabki eslatmani 07:30 ga o'zgartir"*, *"meni Yuki deb chaqir"*.

## Loyiha tuzilishi

```
bot/
  config.py     .env dan sozlamalar
  storage.py    JSON saqlash (atomik yozish + asyncio lock)
  prompt.py     SKILL.md dan tizim prompti + joriy holat snapshot'i
  tools.py      Claude uchun 8 ta tool (vazifa, kayfiyat, odat, eslatma…)
  brain.py      Anthropic chaqiruvi (tool runner, xato boshqaruvi)
  scheduler.py  Daqiqalik tsikl — kunlik va bir martalik eslatmalar
  handlers.py   Telegram buyruqlari va xabarlari
  main.py       Ishga tushirish nuqtasi

.claude/skills/manga-asistent/SKILL.md    Botning xulq-atvori shu yerda
tests/test_logic.py                        API kalitisiz mantiq testlari
```

**Botning xulq-atvorini o'zgartirish uchun `SKILL.md` ni tahrirlang** — kod
tegishi shart emas. Fayl to'g'ridan-to'g'ri tizim promptiga aylanadi.

## Texnik qarorlar

- **Model:** standart `claude-sonnet-5`, `thinking: adaptive` + `effort: low`.
  Fikrlashni butunlay o'chirish tavsiya etilmaydi (tool chaqiruvi oddiy matn
  bo'lib chiqib ketishi mumkin) — shuning uchun past effort tanlandi.
  `.env` da `CLAUDE_MODEL` orqali almashtiriladi.
- **Prompt caching:** tizim prompti (~8 KB) `cache_control` bilan keshlanadi.
  Toollar promptning eng boshida render bo'lgani uchun ular `contextvars`
  yordamida statik — har so'rovda bir xil, ya'ni kesh buzilmaydi.
- **Joriy holat** har navbatda modelga yuboriladi, lekin **usuli modelga bog'liq**:
  Opus 5 / 4.8 / Fable 5 da `role: "system"` xabari sifatida (keshni buzmaydi),
  qolganlarida — jumladan Sonnet 5 da, u bunday xabarlarni qabul qilmaydi va
  400 qaytaradi — user xabari ichidagi `<system-reminder>` blokida.
  Model ro'yxatda bo'lmasa ham, birinchi 400 dan keyin avtomatik o'tadi.
- **Suhbat tarixi** faqat matn sifatida saqlanadi — `tool_use` bloklari
  saqlanmaydi, shuning uchun tarixni qirqishda "yetim" bloklar hosil bo'lmaydi.
- **Eslatmalar** cron o'rniga daqiqalik tsikl bilan: har bir foydalanuvchining
  o'z vaqt mintaqasi bo'lishi mumkin, cron bilan bu murakkablashardi.
- **`refusal` va API xatolari** ushlanadi va foydalanuvchiga tushunarli
  o'zbekcha xabar bilan qaytariladi.

## Test

```bash
python -m tests.test_logic     # API kaliti kerak emas
```

## Chegaralar

- Tibbiy tashxis, aniq dieta yoki mashq dasturi bermaydi.
- Ovozli xabarlarni tushunmaydi (faqat matn).
- Jiddiy ruhiy qiyinchilik belgilarida manga-uslub to'xtaydi va yordam
  manbalari taklif qilinadi (O'zbekiston ishonch telefoni: **1099**).

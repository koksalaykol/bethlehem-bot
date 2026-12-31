# Bethlehem City News botu: kurulum

Bot GitHub üzerinde yaklaşık 50 dakikada bir çalışır; her çalışma bir sonrakini kendisi başlatır. Bilgisayarınızın açık olması gerekmez. Durdurmak için `AUTO_PUBLISH` değişkenini `false` yapın.
`AUTO_PUBLISH` değişkenini `true` yapana kadar hiçbir şey yayınlanmaz.

**Anahtarları ve şifreleri sohbete yazmayın.** Yalnızca aşağıda belirtilen GitHub "Secrets" ekranına girin.

## 1. Instagram
1. Ayarlar → Hesap türü: **Profesyonel hesap**a geçin (İçerik üretici veya İşletme).
2. Adı ve profil fotoğrafını değiştirin.
3. Biyografiye ekleyin: `Independent page, not affiliated with the City of Bethlehem. Posts written with AI.`

## 2. Meta erişim anahtarı (Unified login)
1. https://business.facebook.com adresinde bu sayfa için **ayrı** bir işletme portföyü açın. Şirket portföyünüzü kullanmayın.
2. https://developers.facebook.com/apps → uygulamanız → Use cases → Customize → **API setup with Unified login** ekranında uygulamayı bu portföye bağlayın.
3. **Create new configuration**: `instagram_basic` ve `instagram_content_publish` izinleri bulunmalı. Reklam izinleri gerekmez. Geçerlilik süresi seçilebiliyorsa **süresiz** olanı seçin.
4. **Generate access tokens → Add account** ile Instagram hesabını Tester olarak davet edin; Instagram web'de Ayarlar → Website permissions → Apps and websites → Tester Invites'tan kabul edin.
5. **Generate token** ile anahtarı alın; yalnızca bir kez gösterilir.

Anahtar süreliyse, süresi dolmadan aynı ekrandan yenisini alıp GitHub'daki `IG_ACCESS_TOKEN` değerini güncelleyin.

## 3. Claude API anahtarı
https://platform.claude.com adresinde anahtar oluşturun ve bakiye ekleyin. Aylık harcama sınırı koymanız iyi olur.

## 4. GitHub
1. **Public** bir depo açın (Instagram görsel ve videoları jsDelivr üzerinden buradan indirir; depo private ise yayın çalışmaz).
2. Bu klasörün **içindeki** her şeyi, `.github` klasörü dahil, depoya yükleyin. `.env` dosyası oluşturduysanız onu yüklemeyin.
3. Settings → Secrets and variables → Actions → **Secrets**:
   - `ANTHROPIC_API_KEY`
   - `IG_ACCESS_TOKEN`

## 5. Önce önizleme (önerilir)
Python 3.11+ kurulu bilgisayarda, bu klasörde:

```powershell
python -m pip install -r requirements.txt
```

`.env.example` dosyasını `.env` adıyla kopyalayıp anahtarları girin, sonra:

```powershell
python bot.py check
```
```powershell
python bot.py preview
```

`check` yalnızca Instagram bağlantısını sınar. `preview` gerçek haberlerden görsel, video ve metinleri `preview` klasörüne yazar; yayın yapmaz.

## 6. Yayını başlatma
GitHub → Settings → Secrets and variables → Actions → **Variables** → `AUTO_PUBLISH` = `true`.
İlk gönderi için: Actions → "Haberleri yayinla" → **Run workflow**.

**Durdurmak için** değişkeni `false` yapın.

## Ayarlar (`config.json`)
| Ayar | Anlamı |
|---|---|
| `instagram_username` | Yayın yapılacak hesap. Anahtar birden fazla hesaba erişiyorsa zorunlu. |
| `max_posts_per_day` | Günlük en fazla gönderi (10); yayın saatlerine eşit yayılır. Acil hava uyarıları sınıra takılmaz. |
| `posting_hours` | Bethlehem saatiyle yayın aralığı (07-22). Acil hava uyarıları her saat çıkar. |
| `skip_sensitive` | Ölüm, suç, kaza, suçlama ve siyaset içeren haberleri atlar. |
| `label_as_ai_generated` | Gönderiye Instagram'ın yapay zekâ etiketini ekler. |
| `reels_per_day` | Günlük en fazla Reels videosu (2). `0` yaparsanız yalnızca görsel paylaşılır. |
| `photo_permission_sources` | Haberin kendi fotoğrafını kullanabileceğiniz kaynaklar. Yalnızca **yazılı izin** aldıktan sonra ekleyin. |
| `hashtags`, `model` | Etiketler ve Claude modeli. |

## Fotoğraf ve videolar
- `photos/` klasöründe 21 Bethlehem fotoğrafı var. Hepsi Wikimedia Commons'tan, ticari kullanıma da açık lisanslarla (CC BY, CC BY-SA, kamu malı). Fotoğrafçı ve lisans, görsele ve açıklamaya otomatik yazılır; **bu satırları silmeyin**, lisansın şartıdır.
- Claude habere uygun kareyi seçer; uygun kare yoksa fotoğrafsız tasarım kullanılır. Görselde "File photo" (arşiv fotoğrafı) yazar.
- Reels, aynı fotoğraf ve metinden üretilen 9 saniyelik sessiz bir videodur.
- **Kendi fotoğrafınızı eklemek için:** JPG dosyasını (en az 1280 piksel geniş) `photos/` klasörüne koyup `photos.json` dosyasına kayıt ekleyin. `id` dosya adıyla aynı olmalı:
  `{"id": "main-street", "description": "Main Street shops, winter evening", "credit": "Adınız", "license": "All rights reserved", "license_url": "", "source": ""}`
- **Haberin kendi fotoğrafı için:** Kaynaktan yazılı izin alıp adını listeye ekleyin, örneğin `"photo_permission_sources": ["ArtsQuest"]`. Ad, gönderideki "Source" satırıyla aynı olmalı.

## Nasıl çalışır
1. `sources.py` kaynakları toplar (belediye haberleri ve etkinlik takvimi, ArtsQuest, Lehigh ve Moravian üniversiteleri, Lehigh sporları, kütüphane, havalimanı, D&L yolu, hava durumu), `writer.py` Claude ile seçer ve yazar.
2. İkinci bir Claude çağrısı her metni kaynakla karşılaştırır; uyuşmayan gönderi atılır.
3. Kalanlar öncelik sırasına girer; her turda en fazla bir gönderi yayınlanır.
4. Başarısız yayın tekrar denenmez (çift gönderi olmasın diye); GitHub size hata e-postası gönderir.

Claude isteği güvenlik sınıflandırıcısınca reddedilirse otomatik olarak yedek modele geçer (`fallbacks`). Claude Opus 5.6, API verilerinin 30 gün saklanmasını gerektirir; bot yalnızca herkese açık haber metni gönderir.

Testler: `python -m unittest`

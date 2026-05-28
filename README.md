# 6 Sefer Tekrar Prensibi İçeren Kelime Ezberleme Oyunu

Bu proje, dönem projesindeki kullanıcı hikâyelerine göre **tek kişi tarafından geliştirilmeye uygun** olacak şekilde hazırlanmış bir web uygulamasıdır.

## Öğrenci Bilgileri

- Ad Soyad: Mustafa Ünal
- Öğrenci Numarası: 212803013
- Ekip Durumu: Tek kişi

## Teknoloji

- Python 3.10+
- SQLite
- Python standart kütüphanesi (`http.server`, `sqlite3`, `cgi`)  
- Ek paket kurulumu gerekmez.

## Çalıştırma

Windows:

```bash
python app.py
```

Mac/Linux:

```bash
python3 app.py
```

Tarayıcıdan aç:

```text
http://127.0.0.1:8000
```

Demo kullanıcı:

```text
Kullanıcı adı: demo
Şifre: demo123
```

## Tamamlanan modüller

| İster | Durum |
|---|---|
| Kullanıcı kayıt, giriş, şifremi unuttum | Var |
| Kelime ekleme: İngilizce, Türkçe, örnek cümle, konu, zorluk, resim, opsiyonel ses | Var |
| 6 sefer sınav algoritması | Var |
| Yeni kelime çıkma sayısını değiştirme | Var |
| Analiz raporu ve yazdırma | Var |
| Öğrenilen kelimelerden Wordle | Var |
| Word Chain hikâye ve uygulama içinde kaydedilen görsel | Var |

## 6 sefer algoritması

Bir kelime doğru cevaplandığında seri artar. Seri 6 olunca kelime öğrenilmiş sayılır.

Tekrar aralıkları:

1. 1 gün sonra
2. 1 hafta sonra
3. 1 ay sonra
4. 3 ay sonra
5. 6 ay sonra
6. 1 yıl sonra

Yanlış cevap verilirse seri `0` olur ve süreç başa döner.

Video demosunda gerçek günleri beklememek için **Ayarlar > Demo sınav tarihi** alanı eklendi. Bu alan boşsa gerçek tarih kullanılır.

## Veri tabanı tabloları

- `users`
- `user_settings`
- `words`
- `word_samples`
- `quiz_progress`
- `quiz_attempts`
- `word_chain_stories`
- `sessions`

## GitHub'a gönderme

Bu klasörde git geçmişi oluşturulduysa şunları yapabilirsiniz:

```bash
git remote add origin https://github.com/KULLANICI_ADI/kelime-ezberleme-projesi.git
git branch -M main
git push -u origin main
```

GitHub linkini teslim formuna ekleyin.

## SonarQube

`sonar-project.properties` dosyası hazırdır. SonarQube çalışıyorsa proje kökünde şu komut kullanılabilir:

```bash
sonar-scanner
```

Sonrasında SonarQube ekran görüntüsünü teslim zipinize ekleyin.

## Video için önerilen sıra

1. `demo / demo123` ile giriş yapın.
2. Kelime ekleme ekranından resimli ve örnek cümleli kelime ekleyin.
3. Ayarlardan yeni kelime sayısını değiştirin.
4. Sınav ekranında doğru ve yanlış cevap vererek seri mantığını gösterin.
5. Demo tarihini ilerleterek tekrar aralıklarını gösterin.
6. Analiz raporunu açın ve yazdır düğmesini gösterin.
7. Wordle ve Word Chain ekranlarını açın.

## Notlar

- Uygulama yerel makinede çalışacak şekilde tasarlanmıştır.
- Demo kullanıcıda Wordle ve Word Chain gösterebilmek için 5 kelime öğrenilmiş olarak gelir.
- Kendi hesabınızla tüm modüller boş veri tabanından da kullanılabilir.
# kelime-ezberleme-projesi

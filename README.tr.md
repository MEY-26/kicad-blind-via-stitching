# KiCad için Via Yerleştirme ve Düzenleme

[English](README.md)

Delikli, kör, gömülü veya mikro viaları **istediğin iki bakır katman arasında**
önizle ve yerleştir. Karttaki mevcut viaları filtrele, seç, topluca düzenle
veya sil. KiCad 10 IPC eklentisinin Türkçe ve İngilizce arayüzleri vardır.

## Neden

KiCad'in yaygın via dikiş eklentileri yalnız tüm katmanları delen through via
atar. HDI ve çok katmanlı kartlarda çoğu zaman, örneğin `F.Cu` üzerindeki `GND`
dolgusunu iç sinyal katmanlarını delmeden yalnız `In1.Cu` referans düzlemine
bağlamak gerekir.

## Özellikler

- **Katman aralığı**: başlangıç ve bitiş bakır katmanını seç. Via tipi otomatik
  belirlenir (through, blind veya buried); mikro via için *Mikrovia* kutusunu işaretle.
- KiCad via penceresindeki gibi **via özellikleri**: ön/arka tenting, kaplama
  (covering) ve tıkama (plugging), kapama (capping), doldurma (filling) (her biri
  *Kart katman yapısından*, *Evet* veya *Hayır*) ve halkalar (annular rings).
  Yerleştirmeden sonra KiCad'in kaydettiği değerler kontrol edilir; uyuşmazlık
  olursa değişiklik geri alınır.
- **Desenler**: kare ızgara, kaydırmalı sıralar, altıgen, kenar çiti (1–10 sıra)
  ve kenar çiti + iç ızgara. X ve Y aralıkları bağımsızdır; ızgara kartın ızgara
  orijinine hizalanır, tekrarlanan çalıştırmalar aynı hizada kalır.
- **Alan**:
  - *Net bakır çakışması* — netin dolu bakırının başlangıç ve bitiş katmanında
    (veya aralıktaki her katmanda) bulunduğu yer;
  - *Seçili şekiller / zonlar* — PCB'de seçtiğin dikdörtgen, daire, poligon,
    kapalı çizgi döngüsü veya zonlar (User katmanları dahil herhangi bir katman);
  - *Tüm kart sınırı* — Edge.Cuts sınırı, kesikler hariç.
- **Boşluklar**, yalnız vianın gerçekten geçtiği katmanlarda kontrol edilir:
  diğer netlerin yol, yay, pad, via ve bakır çizimlerine bakır boşluğu; aralığı
  çakışan mevcut deliklere delik-delik boşluğu; kart kenarı boşluğu; via yasaklı
  kural alanları. İsteğe bağlı olarak aynı netin padlerinden ve diğer netlerin
  zon bakırından kaçınılır.
- Hiçbir şey değişmeden önce alanın, izinli bölgenin ve her vianın **önizlemesi**.
  *Viaları yerleştir* kartı yeniden okur, kart değiştiyse işlemi durdurur.
- Vialar `Via Stitching <net> <başlangıç>-<bitiş>` adlı gruba konur. Aynı net
  ve aralıkla sonraki çalıştırma bunları değiştirebilir. KiCad grubu ayrı bir
  işlemde oluşturursa önce grubu, sonra viaları geri almak için iki kez Ctrl+Z kullan.
- **Mevcut vialar** sekmesi: kartta zaten bulunan viaları (elle yerleştirdiklerin
  dahil) net (veya tümü), tam katman aralığı (veya tümü), tip ve konuma göre bul
  (tüm kart, alınan alanın içi veya yalnız PCB'de seçili vialar). Eşleşenler
  önizlemede çizilir; *PCB'de seç* onları KiCad'de seçer, *Sil* tek geri alma
  adımıyla kaldırır. *Değişiklikleri uygula* bulunan tüm viaların çapını,
  deliğini ve yukarıdaki via özelliklerinden istediklerini değiştirir; her alan
  *Aynı kalsın* ile başlar, yalnız değiştirdiklerin yazılır ve KiCad'in kaydettiği
  değerler kontrol edilir. Kilitli vialar, dahil edilmedikçe atlanır.
- *Netclass ölçüleri* via çapını, deliği ve boşluğu net sınıfından yükler.

## Kullanım

1. Zonları doldur (**B**) veya *Hesaplamadan önce zonları doldur* seçeneğini aç.
2. PCB düzenleyici araç çubuğundan **Via Placement & Editing** eklentisini başlat.
3. Neti, başlangıç ve bitiş katmanını, via ölçüsünü, deseni ve alanı seç.
   *Seçili şekiller / zonlar* için bunları PCB'de seç ve *PCB seçimini al*
   düğmesine bas (pencere üstte kalır).
4. **Önizle**'ye bas, çizimi ve sayıyı kontrol et, sonra **Viaları yerleştir**.
5. DRC çalıştır. Seçeneği kapatmadıysan zonlar yerleştirmeden sonra yeniden doldurulur.

KiCad API sunucusu etkin olmalıdır (Tercihler → Eklentiler).

## Notlar ve sınırlar

- Windows / KiCad 10.0 test sürümü. Linux/macOS denenmedi.
- Kılıf içindeki bakır çizimler (logo, bakır yazı) engel sayılmaz; çakışmayı DRC bildirir.
- Delikli padler tüm katmanlardan geçen delik olarak kabul edilir.
- Seçtiğin via tipini ve aralığını üreticinin desteklediğinden emin ol.

## Geliştirme

```
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -p "test_*.py"
python build_pcm.py
```

MIT lisansı.

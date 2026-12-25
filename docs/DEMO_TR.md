# Türkçe hızlı çalıştırma ve sunum rehberi

1. ZIP'i çıkartın. VS Code'da README.md dosyasının bulunduğu klasörü açın.
2. Terminal açın (`Terminal > New Terminal`).
3. Python 3.11+ yüklü olduğunu `python --version` veya `python3 --version` ile kontrol edin.
4. `python demo.py` (Mac: `python3 demo.py`) komutunu çalıştırın.
5. Başlangıçta 9 fonksiyon/metodun 1 tanesi dokümante edilmiş görünür.
6. Ajan geçerli önerileri ve unified diff'i gösterir. Bu aşamada hedef dosyalar henüz değiştirilmemiştir.
7. `APPLY` yazıp Enter'a basın. Demo geçici kopyaya uygulanır, son taramada kapsam %100 olur.
8. `python -m unittest discover -s tests -v` ile ajan testlerini gösterin.
9. `python evaluate.py` ile üç sentetik örnek depo üzerinde değerlendirmeyi tekrarlayın.

Canlı LLM ve Docker isteğe bağlıdır. Temel çalışma için bunlar gerekmez. Gerçek açık kaynak depolardaki ölçümler ve insan değerlendirmeleri ayrıca toplanmalıdır.

# GiaThiTruong

Dữ liệu giá thị trường tự động (Giá vàng, Giá thanh long, Giá gạo & lúa gạo) kèm bản tin âm thanh MP3 phục vụ ứng dụng **Tùm Lum (BradApp)**.

- `fetch_prices.py`: Thu thập dữ liệu (chỉ dùng Python stdlib), xuất ra `docs/data.json`.
- `generate_audio.py`: Đọc `bulletin_text` tạo file `docs/audio/bulletin.mp3` bằng `edge-tts` (`vi-VN-HoaiMyNeural`, dự phòng `gTTS`).
- `.github/workflows/update.yml`: Tự động cập nhật 4 lần/ngày (06:20, 11:20, 15:20, 18:20 giờ Việt Nam).
- GitHub Pages: phục vụ từ thư mục `/docs`.

# Sistem Peminjaman & Pengembalian Buku Perpustakaan

Studi kasus **Perpustakaan Politeknik Negeri Semarang (Polines)** — Kelompok 7.

Aplikasi dibangun dengan **Streamlit** (antarmuka) dan **SQLite** (basis data lokal).
Tidak ada fitur login; aplikasi dijalankan langsung oleh petugas perpustakaan.

## Menjalankan aplikasi

Pertama kali (membuat virtual environment dan memasang dependensi):

```powershell
py -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

Menjalankan aplikasi:

```powershell
.\venv\Scripts\python.exe -m streamlit run app.py
```

Aplikasi terbuka pada `http://localhost:8501`.

Cara paling singkat: klik dua kali `jalankan.bat` (venv dan dependensi dibuat otomatis
jika belum ada).

## Fitur

- **Ringkasan** — statistik koleksi, peminjaman aktif, keterlambatan, dan denda.
- **Koleksi Buku** — tambah, edit, hapus, pencarian, filter jenis, pengelolaan stok, dan nilai pengganti per eksemplar.
- **Anggota** — pendaftaran anggota, NIM unik, status aktif/nonaktif.
- **Peminjaman** — validasi status anggota, stok, maksimal 2 buku, izin khusus Kepala
  Perpustakaan, pencatatan kondisi awal buku, dan jatuh tempo otomatis 7 hari.
- **Pengembalian** — denda keterlambatan Rp1.000 per buku per hari; kerusakan ringan 10%,
  kerusakan berat 50%, dan kehilangan 100% dari nilai pengganti per eksemplar.
- **Laporan & Denda** — riwayat transaksi, rekap denda per anggota, unduh CSV.

## Aturan yang diterapkan

| Aturan | Nilai |
|---|---|
| Masa peminjaman | 7 hari |
| Maksimal peminjaman | 2 buku per anggota |
| Denda keterlambatan | Rp1.000 per buku per hari |
| Denda rusak ringan | 10% dari nilai pengganti buku |
| Denda rusak berat/tidak layak pakai | 50% dari nilai pengganti buku |
| Kehilangan | 100% dari nilai pengganti; Rp0 jika edisi setara diterima dan disetujui petugas |
| Peminjam | Harus mahasiswa aktif dengan NIM |

Nilai pengganti dicatat untuk setiap judul dan sebaiknya diperbarui sesuai bukti harga atau biaya pengadaan ulang. Nilai pada data contoh hanya estimasi.
Untuk buku langka atau mahal, peminjam dapat menyerahkan edisi setara. Setelah buku diterima
dan disetujui petugas, biaya penggantian tidak dikenakan; jika tidak, biaya mengikuti nilai yang
tercatat. Denda keterlambatan tetap dihitung terpisah.

## Struktur proyek

```
app.py            # Antarmuka Streamlit
database.py       # Skema, data contoh, dan logika SQLite
requirements.txt  # Dependensi
perpustakaan.db   # Dibuat otomatis saat aplikasi pertama dijalankan
```

## Deploy ke Streamlit Community Cloud

1. Buka <https://share.streamlit.io> dan login dengan GitHub.
2. Klik **Create app** / **New app**.
3. Pilih repository `Kelompok7-lab123/Kelompok-7`, branch `main`, main file `app.py`.
4. Klik **Deploy**.

Atau gunakan tautan yang sudah terisi otomatis:

```text
https://share.streamlit.io/deploy?repository=Kelompok7-lab123/Kelompok-7&branch=main&mainModule=app.py
```

Catatan: pada Streamlit Community Cloud, file `perpustakaan.db` bersifat sementara
(akan kembali ke data contoh setiap aplikasi di-reboot/redeploy).

## Anggota Kelompok 7

1. Chandra Hernaldi (09)
2. Jauzaa Lubnaa (15)
3. Marahita Aldila S (18)
4. Ranum Darwari (23)
5. Ulung Galih (28)

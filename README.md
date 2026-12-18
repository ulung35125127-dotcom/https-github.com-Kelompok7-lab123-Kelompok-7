# Sistem Peminjaman & Pengembalian Buku Perpustakaan

Studi kasus **Perpustakaan Politeknik Negeri Semarang (Polines)** — Kelompok 7.

Aplikasi dibangun dengan **Streamlit** (antarmuka) dan **SQLite** (basis data lokal).
Semua pengguna login menggunakan akun dengan sandi PBKDF2 ter-hash. Hak akses divalidasi
di backend berdasarkan peran, bukan hanya dari menu yang ditampilkan.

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

- **Mahasiswa/Anggota** — melihat katalog/stok dan nilai pengganti, mengajukan buku,
  memantau status, jatuh tempo, serta laporan pinjaman miliknya sendiri.
- **Staf Perpustakaan/Admin** — mengelola buku/anggota, memproses peminjaman dan pengembalian,
  memverifikasi denda, mengarsipkan buku, mengelola akun mahasiswa, audit, dan laporan.
- **Kepala Perpustakaan** — menyetujui/menolak permohonan khusus di atas 2 buku dan melihat
  ketersediaan stok, audit trail, serta laporan. Akses fitur operasional nomor 2–9 ditolak backend.
- **Pengajuan peminjaman** — permohonan normal maksimal 2 buku diproses staf; permohonan di atas
  2 buku menunggu keputusan Kepala Perpustakaan, lalu diproses staf. Jatuh tempo 7 hari.
- **Denda** — keterlambatan Rp1.000 per buku per hari; kerusakan ringan 10%, rusak berat 50%,
  dan kehilangan 100% dari nilai pengganti per eksemplar.
- **Audit trail** — login, perubahan data, persetujuan, serta percobaan akses yang ditolak dicatat.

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

## Login dan Hak Akses

| Fitur | Mahasiswa/Anggota | Staf Admin Perpus | Kepala Perpustakaan |
|---|---|---|---|
| Login dan dashboard sesuai peran | Ya | Ya | Ya |
| Lihat koleksi/nilai pengganti dan stok | Ya | Ya | Ya |
| Ajukan peminjaman | Milik sendiri | Untuk anggota | Ditolak |
| Proses pinjam/kembali, denda, katalog | Ditolak | Ya | Ditolak |
| Setujui/tolak pengajuan di atas 2 buku | Ditolak | Ditolak | Ya |
| Ganti sandi | Ditolak | Ya | Ditolak |
| Audit trail | Ditolak | Ya | Ya |
| Laporan perpustakaan | Riwayat sendiri | Ya | Ya |

Hak akses Kepala Perpustakaan nomor 2–9 ditolak di backend: (2) pengajuan pinjaman normal,
(3) pengajuan khusus, (4) proses pinjam/kembali, (5) hitung/verifikasi denda, (6) penerimaan
edisi setara buku hilang, (7) tambah/edit buku, (8) pengarsipan, dan (9) ganti sandi. Setiap
fungsi backend memeriksa akun aktif dan izin; akses yang ditolak juga dicatat ke audit trail.

## Penyiapan Akun Awal

Saat belum ada akun, aplikasi menampilkan setup pertama untuk membuat akun mahasiswa, staf,
dan kepala. Siapkan ID anggota aktif untuk akun mahasiswa. Tidak ada akun/password default.

Untuk lokal, atur token acak hanya pada terminal sebelum menjalankan aplikasi:

```powershell
$env:PERPUSTAKAAN_BOOTSTRAP_TOKEN = (py -c "import secrets; print(secrets.token_urlsafe(32))")
.\venv\Scripts\Activate.ps1
streamlit run app.py
```

Masukkan token tersebut pada formulir setup. Di Streamlit Community Cloud, tambahkan token
di **App settings → Secrets**:

```toml
PERPUSTAKAAN_BOOTSTRAP_TOKEN = "token-acak-panjang"
```

Jangan simpan token atau sandi di repository. Sandi pengguna disimpan sebagai hash PBKDF2.
File `.streamlit/secrets.toml` lokal sudah masuk `.gitignore`.

## Struktur proyek

```
app.py            # Antarmuka Streamlit
database.py       # Skema, data contoh, dan logika SQLite
requirements.txt  # Dependensi
requirements-dev.txt # Dependensi aplikasi dan pytest
tests/            # Tes autentikasi, akses, transaksi, migrasi, dan UI
perpustakaan.db   # Dibuat otomatis saat aplikasi pertama dijalankan
```

## Deploy ke Streamlit Community Cloud

1. Buka <https://share.streamlit.io> dan login dengan GitHub.
2. Klik **Create app** / **New app**.
3. Pilih repository `ulung35125127-dotcom/https-github.com-Kelompok7-lab123-Kelompok-7`, branch `main`, main file `app.py`.
4. Klik **Deploy**.

Atau gunakan tautan yang sudah terisi otomatis:

```text
https://share.streamlit.io/deploy?repository=ulung35125127-dotcom/https-github.com-Kelompok7-lab123-Kelompok-7&branch=main&mainModule=app.py
```

Catatan: pada Streamlit Community Cloud, file `perpustakaan.db` bersifat sementara
(akan kembali ke data contoh setiap aplikasi di-reboot/redeploy).

## Pengujian

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\venv\Scripts\python.exe -m pytest -q
```

## Anggota Kelompok 7

1. Chandra Hernaldi (09)
2. Jauzaa Lubnaa (15)
3. Marahita Aldila S (18)
4. Ranum Darwari (23)
5. Ulung Galih (28)

from io import BytesIO
import numpy as np
import pandas as pd

NAMA_BULAN = {
    1: "Januari",
    2: "Februari",
    3: "Maret",
    4: "April",
    5: "Mei",
    6: "Juni",
    7: "Juli",
    8: "Agustus",
    9: "September",
    10: "Oktober",
    11: "November",
    12: "Desember",
}


BULAN_KE_ANGKA = {nama.lower(): angka for angka, nama in NAMA_BULAN.items()}


def _parse_bulan(series: pd.Series) -> pd.Series:
    """Mengubah kolom Bulan (angka 1-12 atau nama bulan Indonesia) menjadi angka 1-12."""
    numeric = pd.to_numeric(series, errors="coerce")
    mapped = series.astype(str).str.strip().str.lower().map(BULAN_KE_ANGKA)
    result = numeric.fillna(mapped)
    return result.where(result.between(1, 12))


def load_data(file_source, include_forecast_mei: bool = True, file_name: str | None = None) -> pd.DataFrame:
    """Membaca data bulanan (.xlsx atau .csv) berbasis Tahun & Bulan (atau fallback Tanggal/Periode)."""
    if hasattr(file_source, "seek"):
        file_source.seek(0)

    detected_name = (file_name or getattr(file_source, "name", "") or str(file_source)).lower()
    if detected_name.endswith(".csv"):
        df = pd.read_csv(file_source)
    else:
        excel = pd.ExcelFile(file_source)
        sheet_target = "Data_Bulanan" if "Data_Bulanan" in excel.sheet_names else excel.sheet_names[0]
        df = pd.read_excel(excel, sheet_name=sheet_target)

    df.columns = [str(col).strip() for col in df.columns]
    if "Total_Penjualan" not in df.columns:
        raise ValueError("Kolom 'Total_Penjualan' tidak ditemukan di dataset.")
    if "Wilayah" not in df.columns:
        df["Wilayah"] = "-"

    if "Tahun" in df.columns and "Bulan" in df.columns:
        df["Tahun"] = pd.to_numeric(df["Tahun"], errors="coerce")
        df["Bulan"] = _parse_bulan(df["Bulan"])
        df = df.dropna(subset=["Tahun", "Bulan"]).copy()
        df["Tahun"] = df["Tahun"].astype(int)
        df["Bulan"] = df["Bulan"].astype(int)
        df["Periode"] = pd.to_datetime(
            dict(year=df["Tahun"], month=df["Bulan"], day=1), errors="coerce"
        )
    else:
        if "Periode" not in df.columns and "Tanggal" in df.columns:
            df = df.rename(columns={"Tanggal": "Periode"})
        if "Periode" not in df.columns:
            raise ValueError(
                "Dataset harus memiliki kolom 'Tahun' dan 'Bulan' (atau 'Tanggal'/'Periode')."
            )
        df["Periode"] = pd.to_datetime(df["Periode"], errors="coerce").dt.to_period("M").dt.to_timestamp()

    df["Total_Penjualan"] = pd.to_numeric(df["Total_Penjualan"], errors="coerce")
    df = df.dropna(subset=["Periode", "Total_Penjualan"]).sort_values("Periode").reset_index(drop=True)
    if df.empty:
        raise ValueError("Dataset kosong atau tidak memiliki nilai Tahun, Bulan, dan Total_Penjualan yang valid.")
    df["Tahun"] = df["Periode"].dt.year
    df["Bulan"] = df["Periode"].dt.month
    df["Nama_Bulan"] = df["Bulan"].map(NAMA_BULAN)

    if not include_forecast_mei:
        # Mei 2026 di sheet Catatan merupakan angka prakiraan BI (*)
        df = df[df["Periode"] < "2026-05-01"].reset_index(drop=True)
    return df


def buat_baris_data(tahun: int, bulan: int, wilayah: str, total_penjualan: float) -> dict:
    """Membuat 1 baris data baru berdasarkan Tahun, Bulan, Wilayah, dan Total_Penjualan."""
    tahun_int = int(tahun)
    bulan_int = int(bulan)
    if not (1900 <= tahun_int <= 2100):
        raise ValueError("Kolom Tahun harus berada di antara 1900 dan 2100.")
    if bulan_int not in NAMA_BULAN:
        raise ValueError("Kolom Bulan harus berada di antara 1 dan 12.")

    wilayah_bersih = str(wilayah).strip()
    if not wilayah_bersih:
        raise ValueError("Kolom Wilayah tidak boleh kosong.")
    if total_penjualan <= 0:
        raise ValueError("Kolom Total_Penjualan harus lebih besar dari 0.")

    tgl = pd.Timestamp(year=tahun_int, month=bulan_int, day=1)
    return {
        "Periode": tgl,
        "Tahun": tahun_int,
        "Bulan": bulan_int,
        "Wilayah": wilayah_bersih,
        "Total_Penjualan": float(total_penjualan),
        "Nama_Bulan": NAMA_BULAN[bulan_int],
    }


def tambah_baris_ke_bawah(df: pd.DataFrame, baris_baru: dict) -> pd.DataFrame:
    """Menambahkan 1 baris data baru di baris paling bawah DataFrame sistem."""
    periode_baru = pd.to_datetime(baris_baru["Periode"])
    if (df["Periode"] == periode_baru).any():
        bulan_str = periode_baru.strftime("%Y-%m")
        raise ValueError(f"Data untuk periode {bulan_str} sudah ada di sistem.")

    df_baru = pd.DataFrame([baris_baru])
    return pd.concat([df, df_baru], ignore_index=True)


def hitung_dekomposisi(df: pd.DataFrame, horizon: int = 6):
    """Menghitung dekomposisi multiplikatif klasik (Ratio-to-Moving-Average) dan proyeksi."""
    if len(df) < 13:
        raise ValueError("Data minimal harus memiliki 13 bulan untuk menghitung CMA 12-bulan.")

    data = df.copy()
    y = data["Total_Penjualan"]

    # 1. Tren Linear (CMAT = a + b*X)
    data["X"] = np.arange(len(data))
    b, a = np.polyfit(data["X"], y, 1)
    data["CMAT"] = a + b * data["X"]

    # 2. Centered Moving Average 12-bulan (MA & CMA)
    data["MA"] = y.rolling(12).mean().shift(-6)
    data["CMA"] = (data["MA"] + data["MA"].shift(1)) / 2

    # 3. Cyclical Factor (CF = CMA / CMAT)
    data["CF"] = data["CMA"] / data["CMAT"]

    # 4. Seasonal Index (SI) dengan Ratio-to-CMA ternormalisasi (total 12 bulan = 12)
    data["Rasio_SI"] = y / data["CMA"]
    si_tabel = (
        data.groupby("Bulan", as_index=False)["Rasio_SI"]
        .mean()
        .rename(columns={"Rasio_SI": "Rata2_Rasio"})
    )
    if si_tabel["Rata2_Rasio"].isna().any() or len(si_tabel) < 12:
        raise ValueError("Data belum cukup untuk membentuk indeks musiman 12 bulan penuh.")

    si_tabel["Rasio"] = si_tabel["Rata2_Rasio"] / si_tabel["Rata2_Rasio"].sum()
    si_tabel["SI"] = si_tabel["Rasio"] * 12
    si_tabel["Nama_Bulan"] = si_tabel["Bulan"].map(NAMA_BULAN)

    si_map = si_tabel.set_index("Bulan")["SI"]
    data["SI"] = data["Bulan"].map(si_map)

    # 5. Forecast historis (CMAT * CF * SI) dan metrik error
    data["Forecast"] = data["CMAT"] * data["CF"] * data["SI"]
    data["Error"] = data["Total_Penjualan"] - data["Forecast"]
    data["Abs_Error"] = data["Error"].abs()
    data["APE_%"] = (data["Abs_Error"] / data["Total_Penjualan"]) * 100

    valid = data.dropna(subset=["Forecast"])
    metrics = {
        "a": float(a),
        "b": float(b),
        "jumlah_data": int(len(data)),
        "jumlah_valid_cma": int(len(valid)),
        "MAD": float(valid["Abs_Error"].mean()),
        "RMSE": float(np.sqrt((valid["Error"] ** 2).mean())),
        "MAPE": float(valid["APE_%"].mean()),
    }

    # 6. Proyeksi ke depan (asumsi CF = 1 -> Forecast = CMAT * SI)
    last_date = data["Periode"].max()
    last_x = int(data["X"].iloc[-1])
    future_dates = pd.date_range(
        start=last_date + pd.DateOffset(months=1), periods=horizon, freq="MS"
    )
    future_x = np.arange(last_x + 1, last_x + 1 + horizon)
    future_df = pd.DataFrame(
        {
            "Periode": future_dates,
            "Tahun": future_dates.year,
            "Bulan": future_dates.month,
            "Nama_Bulan": future_dates.month.map(NAMA_BULAN),
            "X": future_x,
        }
    )
    future_df["CMAT"] = a + b * future_df["X"]
    future_df["SI"] = future_df["Bulan"].map(si_map)
    future_df["Proyeksi"] = future_df["CMAT"] * future_df["SI"]

    return data, si_tabel, future_df, metrics


def export_excel_bytes(hasil: pd.DataFrame, si_tabel: pd.DataFrame, future_df: pd.DataFrame, metrics: dict) -> bytes:
    """Mengekspor hasil dekomposisi lengkap ke file Excel (.xlsx) dalam memori."""
    output = BytesIO()
    metrik_df = pd.DataFrame(
        [
            {"Metrik": "Intercept (a)", "Nilai": metrics["a"]},
            {"Metrik": "Slope (b)", "Nilai": metrics["b"]},
            {"Metrik": "Jumlah Bulan Data", "Nilai": metrics["jumlah_data"]},
            {"Metrik": "Jumlah Bulan Fitted (CMA)", "Nilai": metrics["jumlah_valid_cma"]},
            {"Metrik": "MAPE (%)", "Nilai": metrics["MAPE"]},
            {"Metrik": "MAD", "Nilai": metrics["MAD"]},
            {"Metrik": "RMSE", "Nilai": metrics["RMSE"]},
        ]
    )
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        data_sistem = hasil[["Tahun", "Bulan", "Wilayah", "Total_Penjualan"]]
        data_sistem.to_excel(writer, sheet_name="Data_Bulanan", index=False)
        hasil_export = hasil.drop(columns=["Periode"], errors="ignore")
        hasil_export.to_excel(writer, sheet_name="Perhitungan", index=False)
        si_tabel[["Bulan", "Nama_Bulan", "Rata2_Rasio", "Rasio", "SI"]].to_excel(
            writer, sheet_name="Indeks_Musiman", index=False
        )
        proyeksi_export = future_df[["Tahun", "Bulan", "Nama_Bulan", "X", "CMAT", "SI", "Proyeksi"]]
        proyeksi_export.to_excel(writer, sheet_name="Proyeksi", index=False)
        metrik_df.to_excel(writer, sheet_name="Ringkasan_Metrik", index=False)
    return output.getvalue()

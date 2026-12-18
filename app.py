from pathlib import Path
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from forecasting import (
    NAMA_BULAN,
    buat_baris_data,
    export_excel_bytes,
    hitung_dekomposisi,
    load_data,
    tambah_baris_ke_bawah,
)

DEFAULT_DATA_PATH = Path(__file__).parent / "penjualan_surabaya_bulanan.xlsx"

st.set_page_config(page_title="Peramalan Penjualan Surabaya", layout="wide")
st.title("Dashboard Peramalan Indeks Penjualan Riil (Surabaya)")
st.caption("Sumber: Bank Indonesia, Survei Penjualan Eceran (IPR, rebase 2010=100)")

if "added_rows" not in st.session_state:
    st.session_state["added_rows"] = []
if "active_dataset_id" not in st.session_state:
    st.session_state["active_dataset_id"] = "DEFAULT"

# Menu Tambah Dataset di sidebar
st.sidebar.header("Tambah Dataset")
uploaded_dataset = st.sidebar.file_uploader(
    "Upload Dataset Baru (.xlsx / .csv)",
    type=["xlsx", "csv"],
    help="Dataset baru harus memiliki kolom Tahun, Bulan, dan Total_Penjualan (minimal 24 bulan agar seluruh 12 indeks musiman terbentuk).",
)

if uploaded_dataset is not None:
    dataset_id = f"{uploaded_dataset.name}_{uploaded_dataset.size}"
    file_source = uploaded_dataset
    file_name = uploaded_dataset.name
    using_default = False
    st.sidebar.caption(f"Dataset aktif: **{uploaded_dataset.name}**")
else:
    dataset_id = "DEFAULT"
    file_source = DEFAULT_DATA_PATH
    file_name = DEFAULT_DATA_PATH.name
    using_default = True
    st.sidebar.caption(f"Dataset aktif: **{DEFAULT_DATA_PATH.name}** (Bawaan)")

if st.session_state["active_dataset_id"] != dataset_id:
    st.session_state["active_dataset_id"] = dataset_id
    st.session_state["added_rows"] = []

st.sidebar.divider()

# Sidebar kontrol pengaturan model & pengelolaan input tambahan
st.sidebar.header("Pengaturan")
include_mei = st.sidebar.checkbox(
    "Sertakan Mei 2026 (angka prakiraan BI *)",
    value=True,
    disabled=not using_default,
)
horizon = st.sidebar.slider(
    "Horizon Proyeksi (bulan ke depan)", min_value=1, max_value=12, value=7
)

st.sidebar.divider()
st.sidebar.subheader("Data Tambahan")
jml_tambahan = len(st.session_state["added_rows"])
st.sidebar.write(f"Jumlah baris ditambahkan: **{jml_tambahan}**")

col_sb1, col_sb2 = st.sidebar.columns(2)
with col_sb1:
    if st.button("Hapus Terakhir", disabled=jml_tambahan == 0, use_container_width=True):
        st.session_state["added_rows"].pop()
        st.rerun()
with col_sb2:
    if st.button("Reset Awal", disabled=jml_tambahan == 0, use_container_width=True):
        st.session_state["added_rows"].clear()
        st.rerun()

# Muat data sistem dasar lalu tambahkan input user di baris paling bawah
try:
    apply_mei_filter = include_mei if using_default else True
    df_sistem = load_data(file_source, include_forecast_mei=apply_mei_filter, file_name=file_name)
    for row in st.session_state["added_rows"]:
        periode_row = pd.to_datetime(row["Periode"])
        if (df_sistem["Periode"] == periode_row).any():
            df_sistem = df_sistem[df_sistem["Periode"] != periode_row].reset_index(drop=True)
        df_sistem = tambah_baris_ke_bawah(df_sistem, row)
except Exception as exc:
    st.error(f"Gagal memuat data sistem: {exc}")
    st.stop()

# Form Input Data Baru (Per Kolom)
st.subheader("Tambah Data Baru (Per Kolom)")
st.caption(
    "Masukkan 1 data baru per kolom (Tahun, Bulan, Wilayah, Total_Penjualan). "
    "Data akan ditempatkan di baris paling bawah lalu sistem menghitung ulang dekomposisi & forecast secara otomatis."
)

if "last_added_msg" in st.session_state:
    st.success(st.session_state.pop("last_added_msg"))

next_periode = df_sistem["Periode"].max() + pd.DateOffset(months=1)
default_next_year = int(next_periode.year)
default_next_month = int(next_periode.month)
default_wilayah = str(df_sistem["Wilayah"].iloc[-1]) if "Wilayah" in df_sistem.columns else "Surabaya"
default_penjualan = float(df_sistem["Total_Penjualan"].iloc[-1])
form_suffix = f"{dataset_id}_{jml_tambahan}_{apply_mei_filter}"

with st.form("form_tambah_data"):
    col_thn, col_bln, col_wil, col_jual, col_btn = st.columns([1.3, 1.8, 1.8, 1.8, 1.5])
    with col_thn:
        input_tahun = st.number_input(
            "Tahun",
            min_value=1900,
            max_value=2100,
            value=default_next_year,
            step=1,
            key=f"thn_{form_suffix}",
        )
    with col_bln:
        input_bulan = st.selectbox(
            "Bulan",
            options=list(range(1, 13)),
            index=default_next_month - 1,
            format_func=lambda m: f"{m} - {NAMA_BULAN[m]}",
            key=f"bln_{form_suffix}",
        )
    with col_wil:
        input_wilayah = st.text_input(
            "Wilayah",
            value=default_wilayah,
            key=f"wil_{form_suffix}",
        )
    with col_jual:
        input_penjualan = st.number_input(
            "Total_Penjualan (IPR)",
            min_value=0.1,
            value=default_penjualan,
            step=0.1,
            format="%.1f",
            key=f"jual_{form_suffix}",
        )
    with col_btn:
        st.write("")
        st.write("")
        submitted = st.form_submit_button(
            "Tambah & Hitung Ulang",
            use_container_width=True,
            type="primary",
        )

if submitted:
    try:
        baris_baru = buat_baris_data(input_tahun, input_bulan, input_wilayah, input_penjualan)
        tambah_baris_ke_bawah(df_sistem, baris_baru)
        st.session_state["added_rows"].append(baris_baru)
        st.session_state["last_added_msg"] = (
            f"Data {baris_baru['Nama_Bulan']} {baris_baru['Tahun']} "
            f"({baris_baru['Wilayah']} = {baris_baru['Total_Penjualan']:.1f}) "
            "berhasil ditambahkan di baris paling bawah dan forecast telah dihitung ulang."
        )
        st.rerun()
    except ValueError as err:
        st.error(str(err))

# Hitung dekomposisi ulang sesuai data sistem terkini
try:
    hasil, si_tabel, future_df, metrics = hitung_dekomposisi(df_sistem, horizon=horizon)
except Exception as exc:
    st.error(f"Gagal menghitung dekomposisi: {exc}")
    st.stop()

# KPI Metrics
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Jumlah Bulan", metrics["jumlah_data"])
c2.metric("Tren (a / b)", f"{metrics['a']:.2f} / {metrics['b']:+.2f}")
c3.metric("MAPE (Fitted)", f"{metrics['MAPE']:.2f}%")
c4.metric("MAD", f"{metrics['MAD']:.2f}")
c5.metric("RMSE", f"{metrics['RMSE']:.2f}")

# Grafik Utama: Aktual vs Fitted vs Proyeksi
fig = go.Figure()
fig.add_trace(
    go.Scatter(
        x=hasil["Periode"],
        y=hasil["Total_Penjualan"],
        mode="lines+markers",
        name="Aktual (IPR)",
    )
)
fig.add_trace(
    go.Scatter(
        x=hasil["Periode"],
        y=hasil["Forecast"],
        mode="lines+markers",
        name="Fitted (CMAT × CF × SI)",
    )
)
fig.add_trace(
    go.Scatter(
        x=hasil["Periode"],
        y=hasil["CMAT"],
        mode="lines",
        name="Tren Linear (CMAT)",
        line=dict(dash="dot"),
    )
)
fig.add_trace(
    go.Scatter(
        x=future_df["Periode"],
        y=future_df["Proyeksi"],
        mode="lines+markers",
        name="Proyeksi (CMAT × SI)",
        line=dict(dash="dash"),
    )
)
fig.update_layout(
    title="Perbandingan Aktual, Fitted Dekomposisi, dan Proyeksi",
    xaxis_title="Periode",
    yaxis_title="Indeks Penjualan Riil (IPR)",
    hovermode="x unified",
)
st.plotly_chart(fig, use_container_width=True)

# Grafik Indeks Musiman & Tabel Proyeksi
col_kiri, col_kanan = st.columns(2)
with col_kiri:
    fig_si = px.bar(
        si_tabel,
        x="Nama_Bulan",
        y="SI",
        title="Indeks Musiman (SI) per Bulan",
        text_auto=".3f",
    )
    fig_si.add_hline(y=1.0, line_dash="dash", line_color="red")
    st.plotly_chart(fig_si, use_container_width=True)

with col_kanan:
    st.subheader("Hasil Proyeksi Bulan Berikutnya")
    tampil_future = future_df[
        ["Tahun", "Bulan", "Nama_Bulan", "CMAT", "SI", "Proyeksi"]
    ].copy()
    st.dataframe(tampil_future, use_container_width=True, hide_index=True)

    csv = tampil_future.to_csv(index=False).encode("utf-8")
    col_dl1, col_dl2 = st.columns(2)
    with col_dl1:
        st.download_button(
            "Download Proyeksi (CSV)",
            data=csv,
            file_name="proyeksi_surabaya.csv",
            mime="text/csv",
        )
    with col_dl2:
        xlsx_bytes = export_excel_bytes(hasil, si_tabel, future_df, metrics)
        st.download_button(
            "Download Hasil Lengkap (.xlsx)",
            data=xlsx_bytes,
            file_name="hasil_dekomposisi_surabaya.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

# Tabel Data Sistem & Perhitungan Lengkap
tab_data, tab_hitung = st.tabs(
    ["Data Sistem (Data_Bulanan)", "Tabel Perhitungan Dekomposisi Lengkap"]
)
with tab_data:
    tampil_sistem = df_sistem[
        ["Tahun", "Bulan", "Wilayah", "Total_Penjualan"]
    ].copy()
    st.dataframe(tampil_sistem, use_container_width=True, hide_index=True)

with tab_hitung:
    tampil_hasil = hasil.drop(columns=["Periode"], errors="ignore").copy()
    st.dataframe(tampil_hasil, use_container_width=True, hide_index=True)

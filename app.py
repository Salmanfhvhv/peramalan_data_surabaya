from pathlib import Path
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from forecasting import export_excel_bytes, hitung_dekomposisi, load_data

DEFAULT_DATA_PATH = Path(__file__).parent / "penjualan_surabaya_bulanan.xlsx"

st.set_page_config(page_title="Peramalan Penjualan Surabaya", layout="wide")
st.title("Dashboard Peramalan Indeks Penjualan Riil (Surabaya)")
st.caption("Sumber: Bank Indonesia, Survei Penjualan Eceran (IPR, rebase 2010=100)")

# Sidebar kontrol
st.sidebar.header("Pengaturan")
uploaded_file = st.sidebar.file_uploader("Upload file Excel (opsional)", type=["xlsx"])
file_source = uploaded_file if uploaded_file is not None else DEFAULT_DATA_PATH

include_mei = st.sidebar.checkbox(
    "Sertakan Mei 2026 (angka prakiraan BI *)", value=True
)
horizon = st.sidebar.slider(
    "Horizon Proyeksi (bulan ke depan)", min_value=1, max_value=12, value=7
)

try:
    df = load_data(file_source, include_forecast_mei=include_mei)
    hasil, si_tabel, future_df, metrics = hitung_dekomposisi(df, horizon=horizon)
except Exception as exc:
    st.error(f"Gagal memproses data: {exc}")
    st.stop()

# KPI Metrics
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Jumlah Bulan", metrics["jumlah_data"])
c2.metric("Tren (a / b)", f"{metrics['a']:.2f} / +{metrics['b']:.2f}")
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
        ["Periode", "Nama_Bulan", "CMAT", "SI", "Proyeksi"]
    ].copy()
    tampil_future["Periode"] = tampil_future["Periode"].dt.strftime("%Y-%m")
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

# Tabel Perhitungan Lengkap
with st.expander(
    "Lihat Tabel Perhitungan Lengkap (MA, CMA, CMAT, CF, SI, Error)"
):
    tampil_hasil = hasil.copy()
    tampil_hasil["Periode"] = tampil_hasil["Periode"].dt.strftime("%Y-%m")
    st.dataframe(tampil_hasil, use_container_width=True, hide_index=True)

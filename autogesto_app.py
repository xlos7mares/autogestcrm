import datetime, io, os, sqlite3
import pandas as pd
import plotly.express as px
import streamlit as st
from fpdf import FPDF

DB_PATH = os.path.join("data", "autogesto.db")

def init_db():
    os.makedirs("data", exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS clientes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL,
        telefono TEXT, vehiculo TEXT, matricula TEXT UNIQUE, kilometraje INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS tickets (
        id INTEGER PRIMARY KEY AUTOINCREMENT, cliente_id INTEGER, fecha TEXT,
        servicio TEXT, estado TEXT, costo REAL, notas TEXT)""")
    conn.commit(); conn.close()

def query_df(sql, params=()):
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query(sql, conn, params=params)
    conn.close()
    return df

def pdf_ticket(row):
    pdf = FPDF(); pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, f"AUTOGESTO - TICKET #{int(row['id']):05d}", ln=True, align="C")
    pdf.set_font("Helvetica", "", 11)
    for k in ["fecha", "cliente", "vehiculo", "matricula", "servicio", "estado", "notes"]:
        pdf.cell(0, 8, f"{k.capitalize()}: {row[k]}", ln=True)
    pdf.cell(0, 8, f"Costo: ${float(row['costo']):,.2f}", ln=True)
    return bytes(pdf.output())

def excel_bytes(df_c, df_t):
    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as w:
        df_t.to_excel(w, index=False, sheet_name="Tickets")
        df_c.to_excel(w, index=False, sheet_name="Clientes")
    return out.getvalue()

st.set_page_config(page_title="AutoGesto", layout="wide")

# --- ESTÉTICA INDUSTRIAL: LÁMINA METÁLICA Y ENGRANAJES EN MOVIMIENTO ---
st.markdown("""
<style>
    @keyframes spin-cw {
        from { transform: rotate(0deg); }
        to { transform: rotate(360deg); }
    }
    @keyframes spin-ccw {
        from { transform: rotate(0deg); }
        to { transform: rotate(-360deg); }
    }

    /* Fondo de lámina metálica texturizada (patrón de metal estriado / chapa industrial) */
    .stApp {
        background-color: #0f1115;
        background-image: 
            radial-gradient(circle at 50% 50%, rgba(20, 24, 30, 0.4) 0%, rgba(10, 12, 15, 0.85) 100%),
            linear-gradient(45deg, #171b22 25%, transparent 25%),
            linear-gradient(-45deg, #171b22 25%, transparent 25%),
            linear-gradient(45deg, transparent 75%, #171b22 75%),
            linear-gradient(-45deg, transparent 75%, #171b22 75%);
        background-size: 16px 16px;
        background-position: 0 0, 8px 0, 8px -8px, 0px 8px;
        color: #f1f3f5;
        position: relative;
        overflow-x: hidden;
    }

    /* Engranajes flotantes animados en las esquinas */
    .gear-corner {
        position: fixed;
        pointer-events: none;
        z-index: 0;
        opacity: 0.12;
        fill: #808a96;
    }
    .gear-top-left {
        top: -40px;
        left: -40px;
        width: 180px;
        height: 180px;
        animation: spin-cw 25s linear infinite;
    }
    .gear-top-left-sub {
        top: 90px;
        left: -20px;
        width: 110px;
        height: 110px;
        animation: spin-ccw 16s linear infinite;
    }
    .gear-bottom-right {
        bottom: -50px;
        right: -50px;
        width: 220px;
        height: 220px;
        animation: spin-ccw 30s linear infinite;
    }
    .gear-bottom-right-sub {
        bottom: 120px;
        right: -10px;
        width: 120px;
        height: 120px;
        animation: spin-cw 20s linear infinite;
    }

    /* Traer el contenido al frente */
    .block-container {
        position: relative;
        z-index: 10;
    }

    /* Título principal metálico plateado / cromo */
    h1 {
        background: linear-gradient(135deg, #ffffff 10%, #bdc4cc 50%, #7e8794 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        font-weight: 800 !important;
        letter-spacing: 1px;
        text-shadow: 0px 2px 4px rgba(0, 0, 0, 0.6);
        border-bottom: 1px solid rgba(255, 255, 255, 0.1);
        padding-bottom: 12px;
    }

    /* Tarjetas de métricas tipo bloque de metal */
    [data-testid="stMetric"] {
        background: linear-gradient(145deg, #20242c, #14171c);
        border: 1px solid #3d4552;
        border-radius: 10px;
        padding: 16px 20px;
        box-shadow: inset 0 1px 1px rgba(255,255,255,0.05), 0 6px 16px rgba(0, 0, 0, 0.5);
    }
    [data-testid="stMetricLabel"] {
        color: #9aa2ae !important;
        font-weight: 500;
    }
    [data-testid="stMetricValue"] {
        color: #ffffff !important;
        font-family: 'Courier New', Courier, monospace;
    }

    /* Pestañas de acero cepillado */
    .stTabs [data-baseweb="tab-list"] {
        gap: 6px;
        border-bottom: 1px solid #3d4552;
    }
    .stTabs [data-baseweb="tab"] {
        background-color: #171b22;
        color: #9aa2ae !important;
        border: 1px solid #2f3642;
        border-radius: 6px 6px 0 0;
        padding: 8px 20px;
        font-weight: 600;
    }
    .stTabs [aria-selected="true"] {
        background: linear-gradient(180deg, #323945, #1e232b) !important;
        color: #ffffff !important;
        border-top: 2px solid #8e97a4 !important;
        border-bottom: none !important;
    }

    /* Contenedores y Formularios */
    [data-testid="stForm"] {
        background: rgba(22, 26, 33, 0.9);
        border: 1px solid #353c48;
        border-radius: 10px;
        padding: 24px;
        box-shadow: 0 4px 15px rgba(0, 0, 0, 0.4);
    }
    input, textarea, [data-baseweb="select"] > div {
        background-color: #0e1115 !important;
        color: #ffffff !important;
        border: 1px solid #454f5d !important;
        border-radius: 6px !important;
    }

    /* Botones de acero remachado */
    .stButton > button, .stDownloadButton > button {
        background: linear-gradient(180deg, #424a56, #21262d);
        color: #ffffff !important;
        border: 1px solid #5a6473;
        border-radius: 6px;
        font-weight: 600;
        box-shadow: inset 0 1px 0 rgba(255,255,255,0.1), 0 3px 6px rgba(0,0,0,0.3);
        transition: all 0.2s;
    }
    .stButton > button:hover, .stDownloadButton > button:hover {
        background: linear-gradient(180deg, #535d6c, #2b323b);
        border-color: #a4afbe;
        box-shadow: 0 4px 10px rgba(0,0,0,0.4);
    }
</style>

<!-- SVGs de Engranajes Mecánicos -->
<svg class="gear-corner gear-top-left" viewBox="0 0 100 100">
    <path d="M50 35c-8.3 0-15 6.7-15 15s6.7 15 15 15 15-6.7 15-15-6.7-15-15-15zm0 24c-5 0-9-4-9-9s4-9 9-9 9 4 9 9-4 9-9 9zm0-35c-1.7 0-3 1.3-3 3v4.2c-2.3.5-4.5 1.5-6.5 2.8l-3-3c-1.2-1.2-3.1-1.2-4.2 0l-2.8 2.8c-1.2 1.2-1.2 3.1 0 4.2l3 3c-1.3 2-2.3 4.2-2.8 6.5H30c-1.7 0-3 1.3-3 3v4c0 1.7 1.3 3 3 3h4.2c.5 2.3 1.5 4.5 2.8 6.5l-3 3c-1.2 1.2-1.2 3.1 0 4.2l2.8 2.8c1.2 1.2 3.1 1.2 4.2 0l3-3c2 1.3 4.2 2.3 6.5 2.8V76c0 1.7 1.3 3 3 3h4c1.7 0 3-1.3 3-3v-4.2c2.3-.5 4.5-1.5 6.5-2.8l3 3c1.2 1.2 3.1 1.2 4.2 0l2.8-2.8c1.2-1.2 1.2-3.1 0-4.2l-3-3c1.3-2 2.3-4.2 2.8-6.5H70c1.7 0 3-1.3 3-3v-4c0-1.7-1.3-3-3-3h-4.2c-.5-2.3-1.5-4.5-2.8-6.5l3-3c1.2-1.2 1.2-3.1 0-4.2l-2.8-2.8c-1.2-1.2-3.1-1.2-4.2 0l-3 3c-2-1.3-4.2-2.3-6.5-2.8V27c0-1.7-1.3-3-3-3h-4z"/>
</svg>
<svg class="gear-corner gear-top-left-sub" viewBox="0 0 100 100">
    <path d="M50 35c-8.3 0-15 6.7-15 15s6.7 15 15 15 15-6.7 15-15-6.7-15-15-15zm0 24c-5 0-9-4-9-9s4-9 9-9 9 4 9 9-4 9-9 9zm0-35c-1.7 0-3 1.3-3 3v4.2c-2.3.5-4.5 1.5-6.5 2.8l-3-3c-1.2

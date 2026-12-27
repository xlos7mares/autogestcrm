import base64
import datetime, io, os, sqlite3
import pandas as pd
import plotly.express as px
import streamlit as st
from fpdf import FPDF

DB_PATH = os.path.join("data", "autogesto.db")

GEAR_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
<path fill="#9aa5b4" d="M53 8l2 9a34 34 0 0 1 7 3l8-5 7 7-5 8a34 34 0 0 1 3 7l9 2v10l-9 2a34 34 0 0 1-3 7l5 8-7 7-8-5a34 34 0 0 1-7 3l-2 9H43l-2-9a34 34 0 0 1-7-3l-8 5-7-7 5-8a34 34 0 0 1-3-7l-9-2V45l9-2a34 34 0 0 1 3-7l-5-8 7-7 8 5a34 34 0 0 1 7-3l2-9h10zm-5 24a18 18 0 1 0 0 36 18 18 0 0 0 0-36z"/>
</svg>"""
GEAR_URI = "data:image/svg+xml;base64," + base64.b64encode(GEAR_SVG.encode("utf-8")).decode("ascii")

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
    for k in ["fecha", "cliente", "vehiculo", "matricula", "servicio", "estado", "notas"]:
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

st.markdown(f"""
<style>
    @keyframes ag-spin-cw {{
        from {{ transform: rotate(0deg); }}
        to {{ transform: rotate(360deg); }}
    }}
    @keyframes ag-spin-ccw {{
        from {{ transform: rotate(0deg); }}
        to {{ transform: rotate(-360deg); }}
    }}

    /* Lámina metálica cepillada + remaches leves en el contenedor real de Streamlit */
    [data-testid="stAppViewContainer"], .stApp {{
        background-color: #12151b !important;
        background-image:
            repeating-linear-gradient(
                90deg,
                rgba(255, 255, 255, 0.025) 0px,
                rgba(255, 255, 255, 0.025) 1px,
                transparent 1px,
                transparent 4px
            ),
            repeating-linear-gradient(
                180deg,
                rgba(255, 255, 255, 0.015) 0px,
                rgba(0, 0, 0, 0.22) 2px,
                transparent 5px
            ),
            radial-gradient(circle at 15% 15%, rgba(160, 175, 195, 0.14), transparent 45%),
            radial-gradient(circle at 85% 85%, rgba(120, 135, 155, 0.12), transparent 50%) !important;
        color: #f1f5f9 !important;
    }}

    [data-testid="stHeader"], [data-testid="stToolbar"] {{
        background: transparent !important;
    }}

    /* Engranajes en las 4 esquinas */
    .ag-gear {{
        position: fixed;
        pointer-events: none;
        z-index: 1;
        opacity: 0.16;
        background: url("{GEAR_URI}") center / contain no-repeat;
        filter: drop-shadow(0 0 6px rgba(0, 0, 0, 0.7));
    }}
    .ag-g1 {{ width: 190px; height: 190px; top: -55px; left: -55px; animation: ag-spin-cw 28s linear infinite; }}
    .ag-g2 {{ width: 110px; height: 110px; top: 75px; left: 45px; opacity: 0.11; animation: ag-spin-ccw 18s linear infinite; }}
    .ag-g3 {{ width: 220px; height: 220px; bottom: -65px; right: -65px; animation: ag-spin-ccw 34s linear infinite; }}
    .ag-g4 {{ width: 120px; height: 120px; bottom: 85px; right: 65px; opacity: 0.11; animation: ag-spin-cw 22s linear infinite; }}

    .block-container {{
        position: relative;
        z-index: 2;
    }}

    h1 {{
        background: linear-gradient(180deg, #ffffff 0%, #cbd5e1 55%, #64748b 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        font-weight: 800 !important;
        border-bottom: 1px solid rgba(203, 213, 225, 0.22);
        padding-bottom: 10px;
    }}

    [data-testid="stMetric"] {{
        background: linear-gradient(160deg, rgba(45, 52, 64, 0.88), rgba(20, 24, 31, 0.94));
        border: 1px solid rgba(148, 163, 184, 0.35);
        border-radius: 10px;
        padding: 16px 20px;
        box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.12), 0 8px 20px rgba(0, 0, 0, 0.45);
    }}
    [data-testid="stMetricLabel"] {{ color: #cbd5e1 !important; }}
    [data-testid="stMetricValue"] {{ color: #ffffff !important; font-family: Consolas, monospace; }}

    .stTabs [data-baseweb="tab"] {{
        background: rgba(25, 30, 38, 0.85) !important;
        color: #cbd5e1 !important;
        border: 1px solid rgba(148, 163, 184, 0.25) !important;
        border-radius: 8px 8px 0 0 !important;
    }}
    .stTabs [aria-selected="true"] {{
        background: linear-gradient(180deg, #475569, #1e293b) !important;
        color: #ffffff !important;
        border-bottom-color: transparent !important;
    }}

    [data-testid="stForm"] {{
        background: rgba(20, 24, 31, 0.86) !important;
        border: 1px solid rgba(148, 163, 184, 0.28) !important;
        border-radius: 10px;
        padding: 20px;
    }}
    input, textarea, [data-baseweb="select"] > div {{
        background-color: #0d1015 !important;
        color: #f8fafc !important;
        border-color: rgba(148, 163, 184, 0.35) !important;
    }}
    .stButton > button, .stDownloadButton > button {{
        background: linear-gradient(180deg, #4b5563, #1f2937) !important;
        color: #ffffff !important;
        border: 1px solid rgba(203, 213, 225, 0.35) !important;
    }}
</style>
<div class="ag-gear ag-g1"></div>
<div class="ag-gear ag-g2"></div>
<div class="ag-gear ag-g3"></div>
<div class="ag-gear ag-g4"></div>
""", unsafe_allow_html=True)

init_db()
st.title("AutoGesto CRM (Local)")

df_c = query_df("SELECT * FROM clientes ORDER BY id DESC")
df_t = query_df("""SELECT t.id, t.fecha, c.nombre AS cliente, c.vehiculo, c.matricula,
                   t.servicio, t.estado, t.costo, t.notas
                   FROM tickets t JOIN clientes c ON t.cliente_id = c.id ORDER BY t.id DESC""")

tab1, tab2, tab3, tab4 = st.tabs(["Dashboard", "Clientes", "Tickets", "Excel"])

with tab1:
    m1, m2, m3 = st.columns(3)
    m1.metric("Clientes", len(df_c))
    m2.metric("Tickets", len(df_t))
    m3.metric("Total", f"${df_t['costo'].sum() if not df_t.empty else 0:,.2f}")
    if not df_t.empty:
        fig = px.pie(
            df_t,
            names="estado",
            title="Tickets por estado",
            color_discrete_sequence=["#e2e8f0", "#94a3b8", "#64748b", "#334155"],
        )
        fig.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#f1f5f9",
        )
        st.plotly_chart(fig, use_container_width=True)

with tab2:
    with st.form("fc", clear_on_submit=True):
        nombre = st.text_input("Nombre*")
        tel = st.text_input("Teléfono")
        veh = st.text_input("Vehículo")
        mat = st.text_input("Matrícula*")
        km = st.number_input("Km", 0, step=1000)
        if st.form_submit_button("Guardar"):
            try:
                conn = sqlite3.connect(DB_PATH)
                conn.execute("INSERT INTO clientes (nombre,telefono,vehiculo,matricula,kilometraje) VALUES (?,?,?,?,?)",
                             (nombre, tel, veh, mat.upper().strip(), int(km)))
                conn.commit(); conn.close(); st.rerun()
            except Exception as e:
                st.error(str(e))
    st.dataframe(df_c, use_container_width=True, hide_index=True)

with tab3:
    if df_c.empty:
        st.info("Primero carga un cliente.")
    else:
        opts = {f"{r['nombre']} - {r['matricula']}": int(r["id"]) for _, r in df_c.iterrows()}
        with st.form("ft", clear_on_submit=True):
            cli = st.selectbox("Cliente", list(opts.keys()))
            fec = st.date_input("Fecha", value=datetime.date.today())
            srv = st.text_input("Servicio*")
            est = st.selectbox("Estado", ["Abierto", "En proceso", "Listo", "Entregado"])
            cos = st.number_input("Costo", 0.0, step=10.0)
            nots = st.text_area("Notas")
            if st.form_submit_button("Crear ticket"):
                conn = sqlite3.connect(DB_PATH)
                conn.execute("INSERT INTO tickets (cliente_id,fecha,servicio,estado,costo,notas) VALUES (?,?,?,?,?,?)",
                             (opts[cli], str(fec), srv, est, float(cos), nots))
                conn.commit(); conn.close(); st.rerun()
        st.dataframe(df_t, use_container_width=True, hide_index=True)
        if not df_t.empty:
            tid = st.selectbox("PDF Ticket", df_t["id"].tolist())
            fila = df_t[df_t["id"] == tid].iloc[0]
            st.download_button("Bajar PDF", pdf_ticket(fila), f"ticket_{int(tid):05d}.pdf", "application/pdf")

with tab4:
    st.download_button("Bajar Excel", excel_bytes(df_c, df_t), "autogesto.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

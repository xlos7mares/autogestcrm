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
init_db()
st.title("AutoGesto CRM (Local)")

df_c = query_df("SELECT * FROM clientes ORDER BY id DESC")
df_t = query_df("""SELECT t.id, t.fecha, c.nombre AS cliente, c.vehiculo, c.matricula,
                   t.servicio, t.estado, t.costo, t.notas
                   FROM tickets t JOIN clientes c ON t.cliente_id = c.id ORDER BY t.id DESC""")

tab1, tab2, tab3, tab4 = st.tabs(["Dashboard", "Clientes", "Tickets", "Excel"])

with tab1:
    m1, m2, m3 = st.columns(3)
    m1.metric("Clientes", len(df_c)); m2.metric("Tickets", len(df_t))
    m3.metric("Total", f"${df_t['costo'].sum() if not df_t.empty else 0:,.2f}")
    if not df_t.empty:
        st.plotly_chart(px.pie(df_t, names="estado", title="Por estado"), use_container_width=True)

with tab2:
    with st.form("fc", clear_on_submit=True):
        nombre = st.text_input("Nombre*"); tel = st.text_input("Teléfono")
        veh = st.text_input("Vehículo"); mat = st.text_input("Matrícula*"); km = st.number_input("Km", 0, step=1000)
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
            srv = st.text_input("Servicio*"); est = st.selectbox("Estado", ["Abierto", "En proceso", "Listo", "Entregado"])
            cos = st.number_input("Costo", 0.0, step=10.0); nots = st.text_area("Notas")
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

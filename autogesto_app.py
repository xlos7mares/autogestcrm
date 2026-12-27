import base64, datetime, io, os, sqlite3
import pandas as pd
import plotly.express as px
import streamlit as st
from fpdf import FPDF

DB_PATH = os.path.join("data", "autogesto.db")

GEAR_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
<path fill="#9aa5b4" d="M53 8l2 9a34 34 0 0 1 7 3l8-5 7 7-5 8a34 34 0 0 1 3 7l9 2v10l-9 2a34 34 0 0 1-3 7l5 8-7 7-8-5a34 34 0 0 1-7 3l-2 9H43l-2-9a34 34 0 0 1-7-3l-8 5-7-7 5-8a34 34 0 0 1-3-7l-9-2V45l9-2a34 34 0 0 1 3-7l-5-8 7-7 8 5a34 34 0 0 1 7-3l2-9h10zm-5 24a18 18 0 1 0 0 36 18 18 0 0 0 0-36z"/>
</svg>"""
GEAR_URI = "data:image/svg+xml;base64," + base64.b64encode(GEAR_SVG.encode("utf-8")).decode("ascii")

def get_conn():
    os.makedirs("data", exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def _column_exists(conn, table, col):
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r[1] == col for r in rows)

def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS clientes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre TEXT NOT NULL,
        telefono TEXT,
        vehiculo TEXT,
        matricula TEXT UNIQUE,
        kilometraje INTEGER DEFAULT 0,
        email TEXT DEFAULT '',
        notas TEXT DEFAULT '',
        creado_en TEXT DEFAULT ''
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS tickets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cliente_id INTEGER NOT NULL,
        fecha TEXT NOT NULL,
        servicio TEXT NOT NULL,
        estado TEXT DEFAULT 'Abierto',
        costo REAL DEFAULT 0,
        pagado REAL DEFAULT 0,
        metodo_pago TEXT DEFAULT 'Efectivo',
        proxima_visita TEXT DEFAULT '',
        notas TEXT DEFAULT '',
        FOREIGN KEY (cliente_id) REFERENCES clientes(id)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS repuestos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        codigo TEXT UNIQUE,
        nombre TEXT NOT NULL,
        stock INTEGER DEFAULT 0,
        precio REAL DEFAULT 0
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS seguimientos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cliente_id INTEGER NOT NULL,
        fecha_programada TEXT NOT NULL,
        canal TEXT DEFAULT 'WhatsApp',
        motivo TEXT NOT NULL,
        estado TEXT DEFAULT 'Pendiente',
        FOREIGN KEY (cliente_id) REFERENCES clientes(id)
    )""")

    for col, ddl in [
        ("email", "ALTER TABLE clientes ADD COLUMN email TEXT DEFAULT ''"),
        ("notas", "ALTER TABLE clientes ADD COLUMN notas TEXT DEFAULT ''"),
        ("creado_en", "ALTER TABLE clientes ADD COLUMN creado_en TEXT DEFAULT ''"),
    ]:
        if not _column_exists(conn, "clientes", col):
            c.execute(ddl)

    for col, ddl in [
        ("pagado", "ALTER TABLE tickets ADD COLUMN pagado REAL DEFAULT 0"),
        ("metodo_pago", "ALTER TABLE tickets ADD COLUMN metodo_pago TEXT DEFAULT 'Efectivo'"),
        ("proxima_visita", "ALTER TABLE tickets ADD COLUMN proxima_visita TEXT DEFAULT ''"),
    ]:
        if not _column_exists(conn, "tickets", col):
            c.execute(ddl)

    conn.commit()
    conn.close()

def query_df(sql, params=()):
    conn = get_conn()
    df = pd.read_sql_query(sql, conn, params=params)
    conn.close()
    return df

def _safe_pdf_text(val):
    s = "" if val is None else str(val)
    return s.encode("latin-1", "replace").decode("latin-1")

def pdf_ticket(row):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, _safe_pdf_text(f"AUTOGESTO - ORDEN #{int(row['id']):05d}"), ln=True, align="C")
    pdf.ln(3)
    pdf.set_font("Helvetica", "", 11)
    campos = [
        ("Fecha", row.get("fecha", "")),
        ("Cliente", row.get("cliente", "")),
        ("Telefono", row.get("telefono", "")),
        ("Vehiculo", row.get("vehiculo", "")),
        ("Matricula", row.get("matricula", "")),
        ("Servicio", row.get("servicio", "")),
        ("Estado", row.get("estado", "")),
        ("Metodo de pago", row.get("metodo_pago", "")),
        ("Proxima visita", row.get("proxima_visita", "")),
        ("Notas", row.get("notas", "")),
    ]
    for label, val in campos:
        pdf.multi_cell(0, 7, _safe_pdf_text(f"{label}: {val}"))
    costo = float(row.get("costo") or 0)
    pagado = float(row.get("pagado") or 0)
    saldo = max(costo - pagado, 0.0)
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, _safe_pdf_text(f"Total: ${costo:,.2f}  |  Pagado: ${pagado:,.2f}  |  Saldo: ${saldo:,.2f}"), ln=True)
    return bytes(pdf.output())

def build_deudores_df(df_t):
    cols = [
        "cliente_id", "cliente", "telefono", "matricula",
        "tickets_pendientes", "facturado", "cobrado", "saldo_pendiente"
    ]
    if df_t.empty:
        return pd.DataFrame(columns=cols)
    pend = df_t[df_t["saldo"] > 0.009].copy()
    if pend.empty:
        return pd.DataFrame(columns=cols)
    return (
        pend.groupby(["cliente_id", "cliente", "telefono", "matricula"], as_index=False)
        .agg(
            tickets_pendientes=("id", "count"),
            facturado=("costo", "sum"),
            cobrado=("pagado", "sum"),
            saldo_pendiente=("saldo", "sum"),
        )
        .sort_values("saldo_pendiente", ascending=False)
    )

def excel_bytes(df_c, df_t, df_r, df_s, df_d):
    out = io.BytesIO()
    resumen = pd.DataFrame([{
        "clientes": len(df_c),
        "tickets": len(df_t),
        "facturacion_total": float(df_t["costo"].sum()) if not df_t.empty else 0.0,
        "cobrado_total": float(df_t["pagado"].sum()) if not df_t.empty else 0.0,
        "saldo_pendiente": float(df_t["saldo"].sum()) if not df_t.empty else 0.0,
        "clientes_deudores": len(df_d),
        "seguimientos_pendientes": int((df_s["estado"] == "Pendiente").sum()) if not df_s.empty else 0,
    }])
    with pd.ExcelWriter(out, engine="openpyxl") as w:
        resumen.to_excel(w, index=False, sheet_name="Resumen")
        df_d.to_excel(w, index=False, sheet_name="Deudores")
        df_t.to_excel(w, index=False, sheet_name="Tickets")
        df_c.to_excel(w, index=False, sheet_name="Clientes")
        df_r.to_excel(w, index=False, sheet_name="Repuestos")
        df_s.to_excel(w, index=False, sheet_name="Seguimientos")
    return out.getvalue()

st.set_page_config(page_title="AutoGesto CRM", layout="wide")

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

    [data-testid="stAppViewContainer"],
    [data-testid="stAppViewContainer"] > .main,
    .stApp,
    section.main {{
        background-color: #181c23 !important;
        background-image:
            repeating-linear-gradient(
                105deg,
                rgba(255, 255, 255, 0.045) 0px,
                rgba(255, 255, 255, 0.045) 2px,
                rgba(0, 0, 0, 0.18) 2px,
                rgba(0, 0, 0, 0.18) 6px
            ),
            linear-gradient(135deg, #252b35 0%, #14181f 48%, #202630 100%) !important;
        color: #ffffff !important;
    }}

    [data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"] {{
        background: transparent !important;
    }}

    .ag-gear-css {{
        position: fixed;
        pointer-events: none;
        z-index: 5;
        border-radius: 50%;
        opacity: 0.32;
        background:
            repeating-conic-gradient(
                from 0deg,
                rgba(203, 213, 225, 0.65) 0deg 14deg,
                transparent 14deg 30deg
            );
        -webkit-mask: radial-gradient(circle, transparent 0 34%, #000 35% 68%, transparent 69%);
        mask: radial-gradient(circle, transparent 0 34%, #000 35% 68%, transparent 69%);
    }}
    .ag-gear-css::after {{
        content: "";
        position: absolute;
        inset: 28%;
        border-radius: 50%;
        border: 3px dashed rgba(226, 232, 240, 0.55);
    }}
    .ag-g-tl {{ width: 210px; height: 210px; top: -65px; left: -65px; animation: ag-spin-cw 24s linear infinite; }}
    .ag-g-tr {{ width: 140px; height: 140px; top: -45px; right: -45px; animation: ag-spin-ccw 19s linear infinite; }}
    .ag-g-bl {{ width: 160px; height: 160px; bottom: -55px; left: -55px; animation: ag-spin-ccw 28s linear infinite; }}
    .ag-g-br {{ width: 240px; height: 240px; bottom: -75px; right: -75px; animation: ag-spin-cw 32s linear infinite; }}

    .block-container {{
        position: relative;
        z-index: 10;
    }}

    h1 {{
        background: linear-gradient(180deg, #ffffff 0%, #cbd5e1 60%, #64748b 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        font-weight: 800 !important;
        border-bottom: 1px solid rgba(203, 213, 225, 0.28);
        padding-bottom: 10px;
    }}

    [data-testid="stMetric"] {{
        background: linear-gradient(160deg, rgba(51, 60, 74, 0.9), rgba(20, 24, 31, 0.95)) !important;
        border: 1px solid rgba(148, 163, 184, 0.42) !important;
        border-radius: 10px;
        padding: 16px 20px;
    }}
    [data-testid="stMetricLabel"] {{ color: #ffffff !important; }}
    [data-testid="stMetricValue"] {{ color: #ffffff !important; font-family: Consolas, monospace; }}

    .stTabs [data-baseweb="tab"] {{
        background: rgba(25, 30, 38, 0.9) !important;
        color: #e2e8f0 !important;
        border: 1px solid rgba(148, 163, 184, 0.3) !important;
        border-radius: 8px 8px 0 0 !important;
    }}
    .stTabs [aria-selected="true"] {{
        background: linear-gradient(180deg, #475569, #1e293b) !important;
        color: #ffffff !important;
    }}

    [data-testid="stForm"] {{
        background: rgba(20, 24, 31, 0.88) !important;
        border: 1px solid rgba(148, 163, 184, 0.35) !important;
        border-radius: 10px;
        padding: 20px;
    }}


     /* ===================================================================== */
    /* INICIO: BLOQUE DE COLORES DE TEXTOS, FORMULARIOS Y BOTONES            */
    /* ===================================================================== */
    
 [data-testid="stTextInput"] input,
    [data-testid="stTextArea"] textarea,
    [data-testid="stNumberInput"] input,
    input, textarea, [data-baseweb="select"] > div {{
        background-color: #11161f !important;
        color: #ffffff !important;
        -webkit-text-fill-color: #ffffff !important;
        caret-color: #ffffff !important;
        border-color: rgba(203, 213, 225, 0.55) !important;
    }}

    /* Placeholders (Ej: SAA1001, Corolla...) en blanco suave legible */
    [data-testid="stTextInput"] input::placeholder,
    [data-testid="stTextArea"] textarea::placeholder,
    input::placeholder, textarea::placeholder {{
        color: #cbd5e1 !important;
        -webkit-text-fill-color: #cbd5e1 !important;
        opacity: 0.85 !important;
    }}

    /* Etiquetas de todos los campos (Nombre*, Teléfono, Vehículo, etc.) en blanco puro */
    label,
    label p,
    label span,
    [data-testid="stWidgetLabel"],
    [data-testid="stWidgetLabel"] p,
    [data-testid="stWidgetLabel"] span,
    [data-testid="stWidgetLabel"] div,
    [data-testid="stCaptionContainer"],
    [data-testid="stCaptionContainer"] *,
    .stCheckbox label,
    .stCheckbox label *,
    .stSelectbox label,
    .stSelectbox label *,
    .stDateInput label,
    .stDateInput label *,
    .stNumberInput label,
    .stNumberInput label *,
    .stTextInput label,
    .stTextInput label *,
    .stTextArea label,
    .stTextArea label *,
    h2, h3, .stMarkdown, .stMarkdown p, .stMarkdown div {{
        color: #ffffff !important;
        -webkit-text-fill-color: #ffffff !important;
        opacity: 1 !important;
    }}

    /* Botones + y - del campo Km */
    [data-testid="stNumberInput"] button {{
        background-color: #1e293b !important;
        color: #ffffff !important;
        border-color: rgba(203, 213, 225, 0.4) !important;
    }}
    [data-testid="stNumberInput"] button svg {{
        fill: #ffffff !important;
    }}

    /* Botones principales y de descarga */
    .stButton > button, .stDownloadButton > button {{
        background: linear-gradient(180deg, #4b5563, #1f2937) !important;
        color: #ffffff !important;
        -webkit-text-fill-color: #ffffff !important;
        border: 1px solid rgba(203, 213, 225, 0.4) !important;
    }}

 /* ===================================================================== */
    /* FIN: BLOQUE DE COLORES DE TEXTOS, FORMULARIOS Y BOTONES               */
    /* ===================================================================== */

</style>
<div class="ag-gear-css ag-g-tl"></div>
<div class="ag-gear-css ag-g-tr"></div>
<div class="ag-gear-css ag-g-bl"></div>
<div class="ag-gear-css ag-g-br"></div>
""", unsafe_allow_html=True)

init_db()
st.title("AutoGesto CRM (Local)")

df_c = query_df("SELECT * FROM clientes ORDER BY id DESC")
df_t = query_df("""SELECT t.id, t.cliente_id, t.fecha, c.nombre AS cliente, c.telefono,
                   c.vehiculo, c.matricula, t.servicio, t.estado, t.costo, t.pagado,
                   (COALESCE(t.costo,0) - COALESCE(t.pagado,0)) AS saldo,
                   t.metodo_pago, t.proxima_visita, t.notas
                   FROM tickets t JOIN clientes c ON t.cliente_id = c.id ORDER BY t.id DESC""")
df_r = query_df("SELECT * FROM repuestos ORDER BY nombre ASC")
df_s = query_df("""SELECT s.id, s.cliente_id, c.nombre AS cliente, c.telefono, c.matricula,
                   s.fecha_programada, s.canal, s.motivo, s.estado
                   FROM seguimientos s JOIN clientes c ON s.cliente_id = c.id
                   ORDER BY s.estado DESC, s.fecha_programada ASC""")

df_d = build_deudores_df(df_t)
hoy_str = str(datetime.date.today())
pend_seg = df_s[df_s["estado"] == "Pendiente"] if not df_s.empty else pd.DataFrame()
vencidos = int((pend_seg["fecha_programada"] <= hoy_str).sum()) if not pend_seg.empty else 0

if "mostrar_deudores" not in st.session_state:
    st.session_state.mostrar_deudores = False

st.markdown(
    "<div style='color:#ffffff;-webkit-text-fill-color:#ffffff;font-weight:600;margin-bottom:4px;'>"
    "Buscar en todo el CRM (nombre, matrícula, teléfono, servicio, repuesto o nota)"
    "</div>",
    unsafe_allow_html=True,
)
busqueda_global = st.text_input(
    "Buscar en todo el CRM",
    placeholder="Ej: SAA1001, Corolla, freno, Juan...",
    label_visibility="collapsed",
)
if busqueda_global.strip():
    q = busqueda_global.strip().lower()
    def _filtrar(df):
        if df.empty:
            return df
        return df[df.apply(lambda r: q in " ".join(str(x).lower() for x in r.values), axis=1)]

    with st.expander(f"Resultados para «{busqueda_global.strip()}»", expanded=True):
        rc, rt, rr, rs = _filtrar(df_c), _filtrar(df_t), _filtrar(df_r), _filtrar(df_s)
        if rc.empty and rt.empty and rr.empty and rs.empty:
            st.info("No se encontraron coincidencias.")
        if not rc.empty:
            st.caption(f"Clientes ({len(rc)})")
            st.dataframe(rc, width="stretch", hide_index=True)
        if not rt.empty:
            st.caption(f"Tickets ({len(rt)})")
            st.dataframe(rt[["id", "fecha", "cliente", "matricula", "servicio", "estado", "costo", "pagado", "saldo"]], width="stretch", hide_index=True)
        if not rr.empty:
            st.caption(f"Repuestos ({len(rr)})")
            st.dataframe(rr, width="stretch", hide_index=True)
        if not rs.empty:
            st.caption(f"Seguimientos ({len(rs)})")
            st.dataframe(rs, width="stretch", hide_index=True)

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "Dashboard", "Clientes", "Tickets", "CRM Seguimiento", "Repuestos", "Excel / Backup"
])

with tab1:
    m1, m2, m3, m4, m5 = st.columns(5)
    total_fact = float(df_t["costo"].sum()) if not df_t.empty else 0.0
    total_cob = float(df_t["pagado"].sum()) if not df_t.empty else 0.0
    total_saldo = float(df_t["saldo"].sum()) if not df_t.empty else 0.0
    m1.metric("Clientes", len(df_c))
    m2.metric("Tickets", len(df_t))
    m3.metric("Facturado", f"${total_fact:,.2f}")
    m4.metric("Cobrado", f"${total_cob:,.2f}")
    m5.metric("Saldo Pendiente", f"${total_saldo:,.2f}", delta=f"{vencidos} seg. hoy/venc." if vencidos else None, delta_color="inverse")

    b_col, info_col = st.columns([1, 3])
    if b_col.button("Listar deudores actuales"):
        st.session_state.mostrar_deudores = not st.session_state.mostrar_deudores

    if st.session_state.mostrar_deudores:
        if df_d.empty:
            info_col.success("No hay deudores actuales.")
        else:
            tickets_deben = int((df_t["saldo"] > 0.009).sum())
            info_col.warning(
                f"Deudores actuales: {len(df_d)} clientes | "
                f"{tickets_deben} tickets con saldo | "
                f"Total a cobrar: ${df_d['saldo_pendiente'].sum():,.2f}"
            )
        with st.expander("Deudores actuales", expanded=True):
            if df_d.empty:
                st.info("Todo al día, sin saldos pendientes.")
            else:
                st.dataframe(df_d, width="stretch", hide_index=True)

    if not df_t.empty:
        c_izq, c_der = st.columns(2)
        with c_izq:
            fig = px.pie(df_t, names="estado", title="Tickets por estado",
                         color_discrete_sequence=["#e2e8f0", "#94a3b8", "#64748b", "#334155"])
            fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font_color="#ffffff")
            st.plotly_chart(fig, width="stretch")
        with c_der:
            fig2 = px.bar(df_t.groupby("metodo_pago", as_index=False)["pagado"].sum(),
                          x="metodo_pago", y="pagado", title="Cobrado por método de pago",
                          color_discrete_sequence=["#94a3b8"])
            fig2.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font_color="#ffffff")
            st.plotly_chart(fig2, width="stretch")

    if not pend_seg.empty:
        st.subheader("Seguimientos pendientes")
        st.dataframe(pend_seg[["id", "fecha_programada", "cliente", "telefono", "matricula", "canal", "motivo"]],
                     width="stretch", hide_index=True)

with tab2:
    with st.form("fc", clear_on_submit=True):
        st.subheader("Nuevo cliente")
        a, b, c_col = st.columns(3)
        nombre = a.text_input("Nombre*")
        tel = b.text_input("Teléfono")
        email = c_col.text_input("Email")
        d, e, f_col = st.columns(3)
        veh = d.text_input("Vehículo")
        mat = e.text_input("Matrícula*")
        km = f_col.number_input("Km", 0, step=1000)
        notas_c = st.text_area("Notas del cliente")
        if st.form_submit_button("Guardar cliente"):
            if not nombre.strip() or not mat.strip():
                st.warning("Nombre y matrícula son obligatorios.")
            else:
                try:
                    conn = get_conn()
                    conn.execute(
                        "INSERT INTO clientes (nombre,telefono,email,vehiculo,matricula,kilometraje,notas,creado_en) VALUES (?,?,?,?,?,?,?,?)",
                        (nombre.strip(), tel.strip(), email.strip(), veh.strip(), mat.upper().strip(), int(km), notas_c.strip(), hoy_str)
                    )
                    conn.commit(); conn.close(); st.rerun()
                except Exception as ex:
                    st.error(str(ex))

    buscar_c = st.text_input("Buscar cliente (nombre, matrícula, vehículo o teléfono)")
    vista_c = df_c.copy()
    if buscar_c.strip():
        q = buscar_c.strip().lower()
        mask = vista_c.apply(lambda r: q in " ".join(str(x).lower() for x in r.values), axis=1)
        vista_c = vista_c[mask]
    st.dataframe(vista_c, width="stretch", hide_index=True)

    if not df_c.empty:
        st.subheader("Editar o eliminar cliente")
        c_map = {f"#{r['id']} - {r['nombre']} ({r['matricula']})": int(r["id"]) for _, r in df_c.iterrows()}
        sel_c_lbl = st.selectbox("Seleccionar cliente", list(c_map.keys()), key="sel_c_edit")
        cid_sel = c_map[sel_c_lbl]
        fila_c = df_c[df_c["id"] == cid_sel].iloc[0]

        with st.form("fc_edit"):
            e1, e2, e3 = st.columns(3)
            enom = e1.text_input("Nombre", value=str(fila_c["nombre"] or ""))
            etel = e2.text_input("Teléfono", value=str(fila_c["telefono"] or ""))
            eema = e3.text_input("Email", value=str(fila_c["email"] or ""))
            e4, e5, e6 = st.columns(3)
            eveh = e4.text_input("Vehículo", value=str(fila_c["vehiculo"] or ""))
            emat = e5.text_input("Matrícula", value=str(fila_c["matricula"] or ""))
            ekm = e6.number_input("Km", min_value=0, value=int(fila_c["kilometraje"] or 0), step=1000)
            enot = st.text_area("Notas", value=str(fila_c["notas"] or ""))
            col_upd, col_del = st.columns(2)
            if col_upd.form_submit_button("Actualizar cliente"):
                try:
                    conn = get_conn()
                    conn.execute(
                        "UPDATE clientes SET nombre=?,telefono=?,email=?,vehiculo=?,matricula=?,kilometraje=?,notas=? WHERE id=?",
                        (enom.strip(), etel.strip(), eema.strip(), eveh.strip(), emat.upper().strip(), int(ekm), enot.strip(), cid_sel)
                    )
                    conn.commit(); conn.close(); st.rerun()
                except Exception as ex:
                    st.error(str(ex))
            if col_del.form_submit_button("Eliminar cliente"):
                try:
                    conn = get_conn()
                    conn.execute("DELETE FROM clientes WHERE id=?", (cid_sel,))
                    conn.commit(); conn.close(); st.rerun()
                except sqlite3.IntegrityError:
                    st.error("No se puede eliminar: tiene tickets o seguimientos asociados.")

        hist_t = df_t[df_t["cliente_id"] == cid_sel] if not df_t.empty else pd.DataFrame()
        if not hist_t.empty:
            st.caption("Historial de tickets de este cliente")
            st.dataframe(hist_t[["id", "fecha", "servicio", "estado", "costo", "pagado", "saldo"]], width="stretch", hide_index=True)

with tab3:
    if df_c.empty:
        st.info("Primero carga un cliente en la pestaña Clientes.")
    else:
        opts_c = {f"{r['nombre']} - {r['matricula']}": int(r["id"]) for _, r in df_c.iterrows()}
        with st.form("ft", clear_on_submit=True):
            st.subheader("Nueva orden / ticket")
            t1, t2, t3 = st.columns(3)
            cli = t1.selectbox("Cliente", list(opts_c.keys()))
            fec = t2.date_input("Fecha", value=datetime.date.today())
            est = t3.selectbox("Estado", ["Abierto", "En proceso", "Listo", "Entregado"])
            t4, t5, t6, t7 = st.columns(4)
            srv = t4.text_input("Servicio*")
            cos = t5.number_input("Costo total", 0.0, step=10.0)
            pag = t6.number_input("Pagado / seña", 0.0, step=10.0)
            mpago = t7.selectbox("Método de pago", ["Efectivo", "Transferencia", "Tarjeta", "Mixto"])
            prox = st.date_input("Próxima visita / recordatorio (opcional)", value=None)
            nots = st.text_area("Notas técnicas")
            if st.form_submit_button("Crear ticket"):
                if not srv.strip():
                    st.warning("Indica el servicio.")
                else:
                    conn = get_conn()
                    prox_str = str(prox) if prox else ""
                    conn.execute(
                        "INSERT INTO tickets (cliente_id,fecha,servicio,estado,costo,pagado,metodo_pago,proxima_visita,notas) VALUES (?,?,?,?,?,?,?,?,?)",
                        (opts_c[cli], str(fec), srv.strip(), est, float(cos), float(pag), mpago, prox_str, nots.strip())
                    )
                    if prox:
                        conn.execute(
                            "INSERT INTO seguimientos (cliente_id,fecha_programada,canal,motivo,estado) VALUES (?,?,?,?,?)",
                            (opts_c[cli], prox_str, "WhatsApp", f"Control post-servicio: {srv.strip()}", "Pendiente")
                        )
                    conn.commit(); conn.close(); st.rerun()

        buscar_t = st.text_input("Buscar ticket (cliente, matrícula o servicio)")
        solo_deben = st.checkbox("Mostrar solo tickets con saldo pendiente (deben)")
        vista_t = df_t.copy()
        if buscar_t.strip():
            q = buscar_t.strip().lower()
            mask = vista_t.apply(lambda r: q in " ".join(str(x).lower() for x in r.values), axis=1)
            vista_t = vista_t[mask]
        if solo_deben and not vista_t.empty:
            vista_t = vista_t[vista_t["saldo"] > 0.009]
            st.caption(
                f"Tickets con saldo: {len(vista_t)}  |  "
                f"Clientes distintos: {vista_t['cliente_id'].nunique()}  |  "
                f"Total a cobrar: ${vista_t['saldo'].sum():,.2f}"
            )
        st.dataframe(vista_t[["id", "fecha", "cliente", "matricula", "servicio", "estado", "costo", "pagado", "saldo", "metodo_pago", "proxima_visita"]],
                     width="stretch", hide_index=True)

        if not df_t.empty:
            st.subheader("Gestionar ticket / PDF")
            tid = st.selectbox("Ticket", df_t["id"].tolist(), format_func=lambda x: f"#{int(x):05d}")
            fila = df_t[df_t["id"] == tid].iloc[0]
            with st.form("ft_edit"):
                u1, u2, u3, u4 = st.columns(4)
                uest = u1.selectbox("Estado", ["Abierto", "En proceso", "Listo", "Entregado"],
                                    index=["Abierto", "En proceso", "Listo", "Entregado"].index(fila["estado"]) if fila["estado"] in ["Abierto", "En proceso", "Listo", "Entregado"] else 0)
                ucos = u2.number_input("Costo", 0.0, value=float(fila["costo"] or 0), step=10.0)
                upag = u3.number_input("Pagado", 0.0, value=float(fila["pagado"] or 0), step=10.0)
                ump = u4.selectbox("Método", ["Efectivo", "Transferencia", "Tarjeta", "Mixto"],
                                   index=["Efectivo", "Transferencia", "Tarjeta", "Mixto"].index(fila["metodo_pago"]) if fila["metodo_pago"] in ["Efectivo", "Transferencia", "Tarjeta", "Mixto"] else 0)
                unot = st.text_area("Notas", value=str(fila["notas"] or ""))
                c_save, c_rm = st.columns(2)
                if c_save.form_submit_button("Guardar cambios"):
                    conn = get_conn()
                    conn.execute("UPDATE tickets SET estado=?,costo=?,pagado=?,metodo_pago=?,notas=? WHERE id=?",
                                 (uest, float(ucos), float(upag), ump, unot.strip(), int(tid)))
                    conn.commit(); conn.close(); st.rerun()
                if c_rm.form_submit_button("Eliminar ticket"):
                    conn = get_conn()
                    conn.execute("DELETE FROM tickets WHERE id=?", (int(tid),))
                    conn.commit(); conn.close(); st.rerun()

            st.download_button("Bajar PDF de orden", pdf_ticket(fila.to_dict()), f"orden_{int(tid):05d}.pdf", "application/pdf")

with tab4:
    if df_c.empty:
        st.info("Carga un cliente para agendar seguimientos.")
    else:
        opts_c = {f"{r['nombre']} - {r['matricula']}": int(r["id"]) for _, r in df_c.iterrows()}
        with st.form("fs", clear_on_submit=True):
            s1, s2, s3 = st.columns(3)
            s_cli = s1.selectbox("Cliente", list(opts_c.keys()), key="s_cli")
            s_fec = s2.date_input("Fecha programada", value=datetime.date.today() + datetime.timedelta(days=7))
            s_can = s3.selectbox("Canal", ["WhatsApp", "Llamada", "Email", "Presencial"])
            s_mot = st.text_input("Motivo*")
            if st.form_submit_button("Agendar seguimiento"):
                if s_mot.strip():
                    conn = get_conn()
                    conn.execute("INSERT INTO seguimientos (cliente_id,fecha_programada,canal,motivo,estado) VALUES (?,?,?,?,?)",
                                 (opts_c[s_cli], str(s_fec), s_can, s_mot.strip(), "Pendiente"))
                    conn.commit(); conn.close(); st.rerun()

        st.dataframe(df_s, width="stretch", hide_index=True)
        if not df_s.empty:
            sid = st.selectbox("Marcar seguimiento", df_s["id"].tolist(), format_func=lambda x: f"Seg #{int(x)}")
            b1, b2 = st.columns(2)
            if b1.button("Marcar completado"):
                conn = get_conn()
                conn.execute("UPDATE seguimientos SET estado='Completado' WHERE id=?", (int(sid),))
                conn.commit(); conn.close(); st.rerun()
            if b2.button("Borrar seguimiento"):
                conn = get_conn()
                conn.execute("DELETE FROM seguimientos WHERE id=?", (int(sid),))
                conn.commit(); conn.close(); st.rerun()

with tab5:
    with st.form("fr", clear_on_submit=True):
        r1, r2, r3, r4 = st.columns(4)
        cod = r1.text_input("Código*")
        nom_r = r2.text_input("Repuesto / insumo*")
        stk = r3.number_input("Stock", 0, step=1)
        pre = r4.number_input("Precio unitario", 0.0, step=5.0)
        if st.form_submit_button("Guardar repuesto"):
            if cod.strip() and nom_r.strip():
                try:
                    conn = get_conn()
                    conn.execute("INSERT INTO repuestos (codigo,nombre,stock,precio) VALUES (?,?,?,?)",
                                 (cod.strip().upper(), nom_r.strip(), int(stk), float(pre)))
                    conn.commit(); conn.close(); st.rerun()
                except Exception as ex:
                    st.error(str(ex))
    st.dataframe(df_r, width="stretch", hide_index=True)
    if not df_r.empty:
        rid = st.selectbox("Ajustar stock", df_r["id"].tolist(), format_func=lambda x: f"ID {int(x)}")
        delta = st.number_input("Cambio (+/-)", value=0, step=1)
        if st.button("Aplicar ajuste"):
            conn = get_conn()
            conn.execute("UPDATE repuestos SET stock = MAX(0, stock + ?) WHERE id=?", (int(delta), int(rid)))
            conn.commit(); conn.close(); st.rerun()

with tab6:
    st.download_button(
        "Bajar Excel completo (6 hojas)",
        excel_bytes(df_c, df_t, df_r, df_s, df_d),
        f"autogesto_backup_{hoy_str}.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    if os.path.exists(DB_PATH):
        with open(DB_PATH, "rb") as f:
            st.download_button("Bajar copia de base SQLite (.db)", f.read(), f"autogesto_{hoy_str}.db", "application/octet-stream")

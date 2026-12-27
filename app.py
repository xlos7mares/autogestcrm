import datetime
import streamlit as st
import plotly.express as px

from database import (
    init_db,
    agregar_cliente,
    obtener_clientes,
    agregar_ticket,
    obtener_tickets,
)
from generators import generar_ticket_pdf, generar_excel_bytes

st.set_page_config(page_title="AutoGesto CRM", layout="wide")
init_db()

st.title("AutoGesto CRM - Taller Mecánico")
st.caption("Modo local offline: los datos se guardan en data/autogesto.db")

menu = st.sidebar.radio(
    "Navegación",
    ["Dashboard", "Clientes y Vehículos", "Tickets de Atención", "Planillas y Respaldo"],
)

df_clientes = obtener_clientes()
df_tickets = obtener_tickets()

if menu == "Dashboard":
    col1, col2, col3 = st.columns(3)
    col1.metric("Clientes registrados", len(df_clientes))
    col2.metric("Tickets totales", len(df_tickets))
    ingresos = float(df_tickets["costo"].sum()) if not df_tickets.empty else 0.0
    col3.metric("Facturación acumulada", f"${ingresos:,.2f}")

    if df_tickets.empty:
        st.info("Todavía no hay tickets cargados para mostrar gráficas.")
    else:
        c1, c2 = st.columns(2)
        with c1:
            fig_estado = px.pie(df_tickets, names="estado", title="Tickets por estado")
            st.plotly_chart(fig_estado, use_container_width=True)
        with c2:
            fig_costos = px.bar(
                df_tickets,
                x="fecha",
                y="costo",
                color="estado",
                title="Ingresos por fecha",
            )
            st.plotly_chart(fig_costos, use_container_width=True)

elif menu == "Clientes y Vehículos":
    st.subheader("Nuevo cliente")
    with st.form("form_cliente", clear_on_submit=True):
        nombre = st.text_input("Nombre completo*")
        telefono = st.text_input("Teléfono")
        vehiculo = st.text_input("Vehículo (marca, modelo, año)")
        matricula = st.text_input("Matrícula / Patente*")
        kilometraje = st.number_input("Kilometraje", min_value=0, step=1000)
        enviado = st.form_submit_button("Guardar cliente")

    if enviado:
        if not nombre.strip() or not matricula.strip():
            st.error("Nombre y matrícula son obligatorios.")
        else:
            ok, msg = agregar_cliente(nombre, telefono, vehiculo, matricula, int(kilometraje))
            st.success(msg) if ok else st.error(msg)
            st.rerun()

    st.subheader("Base local de clientes")
    st.dataframe(df_clientes, use_container_width=True, hide_index=True)

elif menu == "Tickets de Atención":
    if df_clientes.empty:
        st.warning("Primero registra al menos un cliente en 'Clientes y Vehículos'.")
    else:
        st.subheader("Crear orden / ticket")
        opciones = {
            f"{row['nombre']} - {row['matricula']} ({row['vehiculo']})": int(row["id"])
            for _, row in df_clientes.iterrows()
        }
        with st.form("form_ticket", clear_on_submit=True):
            seleccion = st.selectbox("Cliente / Vehículo", list(opciones.keys()))
            fecha = st.date_input("Fecha", value=datetime.date.today())
            servicio = st.text_input("Servicio realizado / solicitado*")
            estado = st.selectbox("Estado", ["Abierto", "En proceso", "Listo", "Entregado"])
            costo = st.number_input("Costo ($)", min_value=0.0, step=10.0)
            notas = st.text_area("Notas / diagnóstico")
            crear = st.form_submit_button("Guardar ticket")

        if crear:
            if not servicio.strip():
                st.error("Indica el servicio.")
            else:
                tid = agregar_ticket(
                    opciones[seleccion],
                    str(fecha),
                    servicio,
                    estado,
                    float(costo),
                    notas,
                )
                st.success(f"Ticket #{tid:05d} guardado.")
                st.rerun()

        st.subheader("Tickets registrados y PDF")
        st.dataframe(df_tickets, use_container_width=True, hide_index=True)

        if not df_tickets.empty:
            ticket_ids = df_tickets["id"].tolist()
            elegido = st.selectbox("Descargar PDF del ticket", ticket_ids)
            fila_t = df_tickets[df_tickets["id"] == elegido].iloc[0]
            fila_c = df_clientes[df_clientes["nombre"] == fila_t["cliente"]]
            telefono_c = fila_c.iloc[0]["telefono"] if not fila_c.empty else ""
            km_c = fila_c.iloc[0]["kilometraje"] if not fila_c.empty else 0

            pdf_bytes = generar_ticket_pdf(
                int(fila_t["id"]),
                str(fila_t["fecha"]),
                str(fila_t["cliente"]),
                str(telefono_c),
                str(fila_t["vehiculo"]),
                str(fila_t["matricula"]),
                int(km_c),
                str(fila_t["servicio"]),
                str(fila_t["estado"]),
                float(fila_t["costo"]),
                str(fila_t["notas"] or ""),
            )
            st.download_button(
                "Descargar Ticket PDF",
                data=pdf_bytes,
                file_name=f"ticket_{int(fila_t['id']):05d}.pdf",
                mime="application/pdf",
            )

elif menu == "Planillas y Respaldo":
    st.subheader("Exportar planilla Excel (.xlsx)")
    excel_bytes = generar_excel_bytes(df_clientes, df_tickets)
    st.download_button(
        "Descargar Planilla AutoGesto (.xlsx)",
        data=excel_bytes,
        file_name=f"autogesto_planilla_{datetime.date.today()}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    st.info("Respaldo local: copia la carpeta `data` (en especial `autogesto.db`) a un pendrive o disco externo.")

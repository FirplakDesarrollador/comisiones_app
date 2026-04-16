"""
app.py — Calculadora de Comisiones Firplak
Con persistencia en Supabase: guarda automáticamente cada mes.

Ejecutar: streamlit run app.py
"""

import streamlit as st
import pandas as pd
import zipfile
from io import BytesIO
from calculadora import ejecutar_calculo, generar_excel_salida, generar_validaciones_por_asesor
from db_supabase import guardar_mes, obtener_meses_guardados, cargar_todos_los_meses, eliminar_mes

# =============================================================================
# CONFIGURACIÓN
# =============================================================================

st.set_page_config(page_title="Comisiones Firplak", page_icon="💰",
                   layout="wide", initial_sidebar_state="expanded")

# =============================================================================
# AUTENTICACIÓN
# =============================================================================

def check_password():
    if "authenticated" not in st.session_state:
        st.session_state.authenticated = False
    if st.session_state.authenticated:
        return True
    
    st.markdown("### 🔐 Acceso Restringido")
    st.caption("Calculadora de Comisiones — Firplak")
    password = st.text_input("Contraseña:", type="password", key="pwd")
    if st.button("Ingresar", type="primary"):
        try:
            correct = st.secrets["app"]["password"]
        except (FileNotFoundError, KeyError):
            correct = "firplak2026"
        if password == correct:
            st.session_state.authenticated = True
            st.rerun()
        else:
            st.error("Contraseña incorrecta")
    return False

if not check_password():
    st.stop()

# =============================================================================
# CSS
# =============================================================================

st.markdown("""<style>
div[data-testid="stMetric"] {
    background: #f8f9fa; padding: 12px 16px;
    border-radius: 8px; border-left: 4px solid #1B4F72;
}
</style>""", unsafe_allow_html=True)

# =============================================================================
# SIDEBAR
# =============================================================================

st.sidebar.title("📁 Archivos de Entrada")
st.sidebar.markdown("---")

st.sidebar.subheader("📌 Tabla de Comisiones")
file_tabla = st.sidebar.file_uploader("Tabla de tarifas", type=["xlsx", "xls"], key="tabla")

st.sidebar.markdown("---")
st.sidebar.subheader("📅 Mes a Calcular")

MESES = ["Enero","Febrero","Marzo","Abril","Mayo","Junio",
         "Julio","Agosto","Septiembre","Octubre","Noviembre","Diciembre"]
nombre_mes = st.sidebar.selectbox("Mes:", MESES, index=1)
anio = st.sidebar.number_input("Año:", value=2026, min_value=2024, max_value=2030)

st.sidebar.markdown("---")
st.sidebar.subheader("📄 Archivos del Mes")

file_query = st.sidebar.file_uploader("Query Base (recaudos)", type=["xlsx", "xls"], key="query")
file_ventas = st.sidebar.file_uploader("Ventas Netas", type=["xlsx", "xls"], key="ventas")
file_cartera = st.sidebar.file_uploader("Cartera Vencida", type=["xlsx", "xls"], key="cartera")
file_devol = st.sidebar.file_uploader("Devoluciones", type=["xlsx", "xls"], key="devol")
file_reconc = st.sidebar.file_uploader("Reconciliaciones", type=["xlsx", "xls"], key="reconc")

st.sidebar.markdown("---")
st.sidebar.subheader("⚙️ Modo")
modo = st.sidebar.radio("", ["Producción", "Validación"], index=0)

fases_sel = [1, 2, 3, 4, 5]
if modo == "Validación":
    opcion = st.sidebar.selectbox("Fases:", [
        "Solo Fase 1 (Recaudo)", "Fase 1 + 2 (+ Ventas)",
        "Fase 1 + 2 + 3 (+ Cartera)", "Fase 1 + 2 + 3 + 4 (+ Devol.)",
        "Todas (Completo)",
    ])
    for k, v in {"Solo Fase 1":[1], "1 + 2 (":[1,2], "1 + 2 + 3 (":[1,2,3],
                  "1 + 2 + 3 + 4":[1,2,3,4], "Todas":[1,2,3,4,5]}.items():
        if k in opcion:
            fases_sel = v
            break

# Historial guardado
st.sidebar.markdown("---")
st.sidebar.subheader("💾 Meses Guardados")
meses_guardados = obtener_meses_guardados(anio)
if meses_guardados:
    st.sidebar.success(f"{anio}: {', '.join(meses_guardados)}")
    with st.sidebar.expander("🗑️ Eliminar mes"):
        mes_borrar = st.selectbox("Seleccionar:", meses_guardados, key="borrar")
        if st.button("Eliminar", key="btn_borrar"):
            if eliminar_mes(mes_borrar, anio):
                st.success(f"{mes_borrar} eliminado")
                st.rerun()
else:
    st.sidebar.info(f"No hay meses guardados en {anio}")

# =============================================================================
# PRINCIPAL
# =============================================================================

st.title("💰 Calculadora de Comisiones")
st.caption(f"Firplak — {nombre_mes} {anio}")
st.markdown("---")

c1, c2, c3, c4, c5, c6 = st.columns(6)
with c1: st.metric("Tabla", "✅" if file_tabla else "❌")
with c2: st.metric("Recaudos", "✅" if file_query else "❌")
with c3: st.metric("Ventas", "✅" if file_ventas else "❌")
with c4: st.metric("Cartera", "✅" if file_cartera else "❌")
with c5: st.metric("Devol.", "✅" if file_devol else "❌")
with c6: st.metric("Reconc.", "✅" if file_reconc else "❌")

st.markdown("---")
fases_n = {1:"Recaudo", 2:"Ventas", 3:"Cartera", 4:"Devoluciones", 5:"Reconciliaciones"}
st.markdown("**Fases:** " + " → ".join([f"`{fases_n[f]}`" for f in fases_sel]))

archivos_map = {1: file_query, 2: file_ventas, 3: file_cartera, 4: file_devol, 5: file_reconc}
faltantes = [fases_n[f] for f in fases_sel if archivos_map.get(f) is None]
puede = file_tabla is not None and len(faltantes) == 0
if faltantes:
    st.warning(f"Faltan: {', '.join(faltantes)}")

# =============================================================================
# EJECUCIÓN
# =============================================================================

if st.button("🚀 Calcular Comisiones", disabled=not puede, type="primary", use_container_width=True):
    with st.spinner("Procesando archivos..."):
        try:
            df_tabla = pd.read_excel(file_tabla)
            df_q = pd.read_excel(file_query) if file_query and 1 in fases_sel else None
            df_v = pd.read_excel(file_ventas) if file_ventas and 2 in fases_sel else None
            df_c = pd.read_excel(file_cartera) if file_cartera and 3 in fases_sel else None
            df_d = pd.read_excel(file_devol) if file_devol and 4 in fases_sel else None
            df_r = pd.read_excel(file_reconc) if file_reconc and 5 in fases_sel else None
            
            resultado = ejecutar_calculo(df_q, df_v, df_c, df_d, df_tabla,
                fases_a_ejecutar=fases_sel, df_reconciliaciones=df_r)
            st.session_state["resultado"] = resultado
            
            # Guardar en Supabase automáticamente
            with st.spinner("Guardando en base de datos..."):
                ok, msg = guardar_mes(resultado, nombre_mes, anio)
                if ok:
                    st.success(f"✅ Cálculo completado y guardado — {msg}")
                else:
                    st.warning(f"⚠️ Cálculo completado pero no se guardó: {msg}")
            
            # Generar validaciones por asesor con TODOS los meses guardados
            with st.spinner("Generando validaciones por asesor..."):
                todos_meses = cargar_todos_los_meses(anio)
                if not todos_meses:
                    # Fallback: solo el mes actual
                    todos_meses = {nombre_mes: resultado}
                st.session_state["archivos_asesor"] = generar_validaciones_por_asesor(todos_meses)
                st.session_state["meses_incluidos"] = list(todos_meses.keys())
            
        except Exception as e:
            st.error(f"Error: {str(e)}")
            import traceback
            st.code(traceback.format_exc())

# =============================================================================
# RESULTADOS
# =============================================================================

if "resultado" in st.session_state:
    resultado = st.session_state["resultado"]
    r = resultado["resumen"]
    
    if "error" in r:
        st.error("Error. Revise validaciones.")
    else:
        st.markdown("---")
        st.subheader(f"📊 Resultados — {nombre_mes} {anio}")
        
        c1, c2, c3, c4, c5, c6 = st.columns(6)
        with c1: st.metric("Asesores", r["total_asesores"])
        with c2: st.metric("Recaudo", f"${r['total_comision_recaudo']:,.0f}")
        with c3: st.metric("Ventas", f"${r['total_comision_ventas']:,.0f}")
        with c4: st.metric("Cartera", f"${r['total_penalizacion_cartera']:,.0f}")
        with c5: st.metric("Reconc.", f"${r.get('total_comision_reconciliacion',0):,.0f}")
        with c6: st.metric("TOTAL", f"${r['total_comision_final']:,.0f}")
        
        st.markdown("### Comisiones por Asesor")
        df_d = resultado["comisiones_finales"].copy()
        money_cols = [c for c in df_d.columns if c != "Asesor"]
        st.dataframe(df_d.style.format({c: "${:,.2f}" for c in money_cols}),
            use_container_width=True, hide_index=True)
        
        tab1, tab2 = st.tabs(["📋 Validaciones", "🔍 Auditoría"])
        with tab1:
            df_val = resultado["validaciones"]
            if not df_val.empty:
                for tipo, count in df_val["tipo"].value_counts().items():
                    emoji = {"error":"🔴","alerta":"🟡","no_encontrado":"🟠","excluido":"⚪",
                             "info":"🔵","conflicto":"🟣","doble_afectacion":"🔶"}.get(tipo,"⚫")
                    st.write(f"{emoji} **{tipo}**: {count}")
                filtro = st.selectbox("Filtrar:", ["Todos"] + df_val["tipo"].unique().tolist(), key="fv")
                st.dataframe(df_val if filtro == "Todos" else df_val[df_val["tipo"]==filtro],
                    use_container_width=True, hide_index=True)
        with tab2:
            df_aud = resultado["auditoria"]
            if not df_aud.empty:
                st.write(f"**{len(df_aud)}** registros")
                ff = st.selectbox("Filtrar:", ["Todas"] + df_aud["fase"].unique().tolist(), key="fa")
                st.dataframe(df_aud if ff == "Todas" else df_aud[df_aud["fase"]==ff],
                    use_container_width=True, hide_index=True)
        
        # =====================================================================
        # DESCARGAS
        # =====================================================================
        
        st.markdown("---")
        st.subheader("📥 Descargas del Mes")
        excel_out = generar_excel_salida(resultado)
        
        c1, c2, c3 = st.columns(3)
        with c1:
            st.download_button("📊 Comisiones Finales", excel_out["comisiones_bytes"],
                f"comisiones_{nombre_mes.lower()}_{anio}.xlsx", use_container_width=True)
        with c2:
            st.download_button("🔍 Auditoría", excel_out["auditoria_bytes"],
                f"auditoria_{nombre_mes.lower()}_{anio}.xlsx", use_container_width=True)
        with c3:
            st.download_button("⚠️ Validaciones", excel_out["validaciones_bytes"],
                f"validaciones_{nombre_mes.lower()}_{anio}.xlsx", use_container_width=True)
        
        # Validaciones por asesor (con todos los meses acumulados)
        if "archivos_asesor" in st.session_state:
            st.markdown("---")
            meses_inc = st.session_state.get("meses_incluidos", [nombre_mes])
            st.subheader(f"👤 Validaciones por Asesor ({', '.join(meses_inc)})")
            st.caption("Cada archivo tiene una pestaña por mes guardado")
            
            archivos_asesor = st.session_state["archivos_asesor"]
            
            buf_zip = BytesIO()
            with zipfile.ZipFile(buf_zip, "w") as zf:
                for asesor, data in archivos_asesor.items():
                    nombre = asesor.replace(" ","_")
                    for cf, ct in {"á":"a","é":"e","í":"i","ó":"o","ú":"u","ñ":"n"}.items():
                        nombre = nombre.replace(cf, ct)
                    zf.writestr(f"Validacion_{nombre}_{anio}.xlsx", data)
            
            st.download_button(f"📦 Todas las validaciones — {anio} (ZIP)", buf_zip.getvalue(),
                f"validaciones_asesores_{anio}.zip", use_container_width=True)
            
            with st.expander("Descargar individualmente"):
                cols = st.columns(3)
                for i, (asesor, data) in enumerate(sorted(archivos_asesor.items())):
                    with cols[i%3]:
                        st.download_button(f"📄 {asesor}", data,
                            f"Validacion_{asesor.replace(' ','_')}_{anio}.xlsx", key=f"dl_{i}")

st.markdown("---")
st.caption("Calculadora de Comisiones Firplak v2.0 — Sin IA, sin tokens")

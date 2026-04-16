"""
db_supabase.py — Integración con Supabase para persistir datos entre sesiones.

Guarda y recupera comisiones, auditoría y validaciones por mes.
"""

import pandas as pd
import streamlit as st
from supabase import create_client


def get_supabase_client():
    """Crea cliente de Supabase usando secrets de Streamlit."""
    try:
        url = st.secrets["supabase"]["url"]
        key = st.secrets["supabase"]["key"]
        return create_client(url, key)
    except (FileNotFoundError, KeyError):
        return None


# =============================================================================
# GUARDAR DATOS
# =============================================================================

def guardar_mes(resultado: dict, mes: str, anio: int = 2026):
    """
    Guarda los resultados de un mes en Supabase.
    Elimina datos previos del mismo mes/año antes de insertar.
    """
    client = get_supabase_client()
    if not client:
        return False, "Supabase no configurado"
    
    try:
        # 1. Borrar datos previos del mismo mes
        client.table("comisiones_mensuales").delete().eq("mes", mes).eq("anio", anio).execute()
        client.table("auditoria_mensual").delete().eq("mes", mes).eq("anio", anio).execute()
        client.table("validaciones_mensuales").delete().eq("mes", mes).eq("anio", anio).execute()
        
        # 2. Guardar comisiones finales
        df_com = resultado["comisiones_finales"]
        if not df_com.empty:
            registros_com = []
            for _, row in df_com.iterrows():
                registros_com.append({
                    "mes": mes,
                    "anio": anio,
                    "asesor": row["Asesor"],
                    "comision_recaudo": float(row.get("Comision_Recaudo", 0)),
                    "comision_ventas": float(row.get("Comision_Ventas", 0)),
                    "penalizacion_cartera": float(row.get("Penalizacion_Cartera", 0)),
                    "penalizacion_devoluciones": float(row.get("Penalizacion_Devoluciones", 0)),
                    "comision_reconciliacion": float(row.get("Comision_Reconciliacion", 0)),
                    "comision_final": float(row.get("Comision_Final", 0)),
                })
            client.table("comisiones_mensuales").insert(registros_com).execute()
        
        # 3. Guardar auditoría (en lotes de 500 para evitar timeout)
        df_aud = resultado["auditoria"]
        if not df_aud.empty:
            registros_aud = []
            for _, row in df_aud.iterrows():
                registros_aud.append({
                    "mes": mes,
                    "anio": anio,
                    "fase": str(row.get("fase", "")),
                    "archivo_origen": str(row.get("archivo_origen", "")),
                    "fila_origen": int(row.get("fila_origen", 0)) if pd.notna(row.get("fila_origen")) else 0,
                    "numero_documento": str(row.get("numero_documento", "")),
                    "asesor": str(row.get("asesor", "")),
                    "codigo_cliente": str(row.get("codigo_cliente", "")),
                    "nombre_cliente": str(row.get("nombre_cliente", ""))[:200],
                    "tipo_cliente": str(row.get("tipo_cliente", "")),
                    "base_valor": float(row.get("base_valor", 0)),
                    "porcentaje": float(row.get("porcentaje", 0)),
                    "valor_calculado": float(row.get("valor_calculado", 0)),
                    "tipo_operacion": str(row.get("tipo_operacion", "")),
                    "metodo_clasificacion": str(row.get("metodo_clasificacion", ""))[:100],
                    "observaciones": str(row.get("observaciones", ""))[:500],
                })
            
            # Insertar en lotes
            batch_size = 500
            for i in range(0, len(registros_aud), batch_size):
                batch = registros_aud[i:i+batch_size]
                client.table("auditoria_mensual").insert(batch).execute()
        
        # 4. Guardar validaciones
        df_val = resultado["validaciones"]
        if not df_val.empty:
            registros_val = []
            for _, row in df_val.iterrows():
                registros_val.append({
                    "mes": mes,
                    "anio": anio,
                    "tipo": str(row.get("tipo", "")),
                    "fase": str(row.get("fase", "")),
                    "archivo_origen": str(row.get("archivo_origen", "")),
                    "fila_origen": int(row.get("fila_origen", 0)) if pd.notna(row.get("fila_origen")) else 0,
                    "asesor": str(row.get("asesor", "")),
                    "codigo_cliente": str(row.get("codigo_cliente", "")),
                    "nombre_cliente": str(row.get("nombre_cliente", ""))[:200],
                    "detalle": str(row.get("detalle", ""))[:500],
                    "valor_involucrado": float(row.get("valor_involucrado", 0)),
                })
            
            batch_size = 500
            for i in range(0, len(registros_val), batch_size):
                batch = registros_val[i:i+batch_size]
                client.table("validaciones_mensuales").insert(batch).execute()
        
        return True, f"Guardado: {len(df_com)} comisiones, {len(df_aud)} auditorías, {len(df_val)} validaciones"
    
    except Exception as e:
        return False, f"Error guardando en Supabase: {str(e)}"


# =============================================================================
# LEER DATOS
# =============================================================================

def obtener_meses_guardados(anio: int = 2026) -> list:
    """Retorna lista de meses que ya están guardados en Supabase."""
    client = get_supabase_client()
    if not client:
        return []
    
    try:
        r = client.table("comisiones_mensuales").select("mes").eq("anio", anio).execute()
        meses = list(set(row["mes"] for row in r.data))
        # Ordenar por número de mes
        orden = {"Enero":1, "Febrero":2, "Marzo":3, "Abril":4, "Mayo":5, "Junio":6,
                 "Julio":7, "Agosto":8, "Septiembre":9, "Octubre":10, "Noviembre":11, "Diciembre":12}
        meses.sort(key=lambda m: orden.get(m, 99))
        return meses
    except:
        return []


def cargar_resultado_mes(mes: str, anio: int = 2026) -> dict:
    """Carga un resultado completo de un mes desde Supabase."""
    client = get_supabase_client()
    if not client:
        return None
    
    try:
        # Comisiones
        r_com = client.table("comisiones_mensuales").select("*").eq("mes", mes).eq("anio", anio).execute()
        if not r_com.data:
            return None
        
        df_com = pd.DataFrame(r_com.data)
        df_com = df_com.rename(columns={
            "asesor": "Asesor",
            "comision_recaudo": "Comision_Recaudo",
            "comision_ventas": "Comision_Ventas",
            "penalizacion_cartera": "Penalizacion_Cartera",
            "penalizacion_devoluciones": "Penalizacion_Devoluciones",
            "comision_reconciliacion": "Comision_Reconciliacion",
            "comision_final": "Comision_Final",
        })
        cols_keep = ["Asesor", "Comision_Recaudo", "Comision_Ventas", "Penalizacion_Cartera",
                     "Penalizacion_Devoluciones", "Comision_Reconciliacion", "Comision_Final"]
        df_com = df_com[[c for c in cols_keep if c in df_com.columns]]
        
        # Auditoría (paginar para superar límite de 1000 filas)
        all_aud = []
        offset = 0
        page_size = 1000
        while True:
            r_aud = client.table("auditoria_mensual").select("*").eq("mes", mes).eq("anio", anio).range(offset, offset + page_size - 1).execute()
            if not r_aud.data:
                break
            all_aud.extend(r_aud.data)
            if len(r_aud.data) < page_size:
                break
            offset += page_size
        df_aud = pd.DataFrame(all_aud) if all_aud else pd.DataFrame()
        
        # Validaciones
        r_val = client.table("validaciones_mensuales").select("*").eq("mes", mes).eq("anio", anio).execute()
        df_val = pd.DataFrame(r_val.data) if r_val.data else pd.DataFrame()
        
        return {
            "comisiones_finales": df_com,
            "auditoria": df_aud,
            "validaciones": df_val,
            "resumen": {
                "total_asesores": len(df_com),
                "total_comision_recaudo": df_com["Comision_Recaudo"].sum() if "Comision_Recaudo" in df_com.columns else 0,
                "total_comision_ventas": df_com["Comision_Ventas"].sum() if "Comision_Ventas" in df_com.columns else 0,
                "total_penalizacion_cartera": df_com["Penalizacion_Cartera"].sum() if "Penalizacion_Cartera" in df_com.columns else 0,
                "total_penalizacion_devoluciones": df_com["Penalizacion_Devoluciones"].sum() if "Penalizacion_Devoluciones" in df_com.columns else 0,
                "total_comision_reconciliacion": df_com["Comision_Reconciliacion"].sum() if "Comision_Reconciliacion" in df_com.columns else 0,
                "total_comision_final": df_com["Comision_Final"].sum() if "Comision_Final" in df_com.columns else 0,
            }
        }
    except Exception as e:
        return None


def cargar_todos_los_meses(anio: int = 2026) -> dict:
    """Carga todos los meses guardados. Retorna {nombre_mes: resultado_dict}."""
    meses = obtener_meses_guardados(anio)
    resultados = {}
    for mes in meses:
        r = cargar_resultado_mes(mes, anio)
        if r:
            resultados[mes] = r
    return resultados


def eliminar_mes(mes: str, anio: int = 2026) -> bool:
    """Elimina los datos de un mes de Supabase."""
    client = get_supabase_client()
    if not client:
        return False
    
    try:
        client.table("comisiones_mensuales").delete().eq("mes", mes).eq("anio", anio).execute()
        client.table("auditoria_mensual").delete().eq("mes", mes).eq("anio", anio).execute()
        client.table("validaciones_mensuales").delete().eq("mes", mes).eq("anio", anio).execute()
        return True
    except:
        return False

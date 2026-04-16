"""
calculadora.py — Orquestador principal del cálculo de comisiones.

Coordina las 4 fases, consolida resultados y genera archivos de salida.
"""

import pandas as pd
from io import BytesIO
from utils import construir_mapa_asesores
from reglas import (
    fase1_recaudo, fase2_ventas, fase3_cartera, fase4_devoluciones,
    fase5_reconciliaciones, detectar_doble_afectacion
)
from validaciones import RegistroValidaciones, RegistroAuditoria


def cargar_tabla_comisiones(df: pd.DataFrame) -> dict:
    """Carga y construye el mapa de asesores desde la tabla de comisiones."""
    # Normalizar nombres de columnas
    df.columns = df.columns.str.strip()
    
    # Renombrar si es necesario
    col_map = {}
    for c in df.columns:
        cl = c.lower().strip()
        if "asesor" in cl:
            col_map[c] = "Asesor"
        elif "tipo" in cl and "cliente" in cl:
            col_map[c] = "Tipo de Cliente"
        elif "comision" in cl and "base" not in cl:
            col_map[c] = "Comision"
        elif "base" in cl:
            col_map[c] = "Base comision"
    
    df = df.rename(columns=col_map)
    
    return construir_mapa_asesores(df)


def ejecutar_calculo(
    df_query_base: pd.DataFrame,
    df_ventas_netas: pd.DataFrame,
    df_cartera: pd.DataFrame,
    df_devoluciones: pd.DataFrame,
    df_tabla_comisiones: pd.DataFrame,
    fases_a_ejecutar: list = None,
    df_reconciliaciones: pd.DataFrame = None
) -> dict:
    """
    Ejecuta el cálculo completo de comisiones.
    
    Args:
        df_query_base: DataFrame del query de recaudos
        df_ventas_netas: DataFrame de ventas netas (ventas + NC consolidadas)
        df_cartera: DataFrame de cartera vencida
        df_devoluciones: DataFrame de devoluciones
        df_tabla_comisiones: DataFrame con tabla de tarifas
        fases_a_ejecutar: Lista de fases [1,2,3,4,5]. None = todas.
        df_reconciliaciones: DataFrame de reconciliaciones
    
    Returns:
        dict con:
            comisiones_finales: DataFrame
            auditoria: DataFrame
            validaciones: DataFrame
            resumen: dict
    """
    if fases_a_ejecutar is None:
        fases_a_ejecutar = [1, 2, 3, 4, 5]
    
    validaciones = RegistroValidaciones()
    auditoria = RegistroAuditoria()
    
    # Cargar tabla de comisiones
    mapa_asesores = cargar_tabla_comisiones(df_tabla_comisiones)
    
    if not mapa_asesores:
        validaciones.agregar("error", "Inicialización",
                           "Tabla de comisiones vacía o mal formateada")
        return _resultado_vacio(validaciones, auditoria)
    
    # Registrar asesores cargados
    validaciones.agregar("info", "Inicialización",
                        f"Asesores en tabla: {len(mapa_asesores)}")
    
    # Ejecutar fases
    df_recaudo = pd.DataFrame(columns=["Asesor", "Comision_Recaudo"])
    df_ventas = pd.DataFrame(columns=["Asesor", "Comision_Ventas"])
    df_pen_cartera = pd.DataFrame(columns=["Asesor", "Penalizacion_Cartera"])
    df_pen_devol = pd.DataFrame(columns=["Asesor", "Penalizacion_Devoluciones"])
    df_reconc = pd.DataFrame(columns=["Asesor", "Comision_Reconciliacion"])
    
    if 1 in fases_a_ejecutar and df_query_base is not None:
        df_recaudo = fase1_recaudo(df_query_base, mapa_asesores, validaciones, auditoria)
    
    if 2 in fases_a_ejecutar and df_ventas_netas is not None:
        df_ventas = fase2_ventas(df_ventas_netas, mapa_asesores, validaciones, auditoria)
    
    if 3 in fases_a_ejecutar and df_cartera is not None:
        df_pen_cartera = fase3_cartera(df_cartera, mapa_asesores, validaciones, auditoria)
    
    if 4 in fases_a_ejecutar and df_devoluciones is not None:
        df_pen_devol = fase4_devoluciones(df_devoluciones, mapa_asesores, validaciones, auditoria)
    
    if 5 in fases_a_ejecutar and df_reconciliaciones is not None:
        df_reconc = fase5_reconciliaciones(df_reconciliaciones, mapa_asesores, validaciones, auditoria)
    
    # Detectar doble afectación
    if 3 in fases_a_ejecutar and 4 in fases_a_ejecutar:
        detectar_doble_afectacion(auditoria, validaciones)
    
    # Consolidar
    todos_asesores = set()
    for df_temp in [df_recaudo, df_ventas, df_pen_cartera, df_pen_devol, df_reconc]:
        if not df_temp.empty and "Asesor" in df_temp.columns:
            todos_asesores.update(df_temp["Asesor"].tolist())
    
    if not todos_asesores:
        validaciones.agregar("alerta", "Consolidado", "No se encontraron asesores con comisiones")
        return _resultado_vacio(validaciones, auditoria)
    
    df_final = pd.DataFrame({"Asesor": sorted(todos_asesores)})
    
    # Merge de cada fase
    if not df_recaudo.empty:
        df_final = df_final.merge(df_recaudo, on="Asesor", how="left")
    else:
        df_final["Comision_Recaudo"] = 0.0
    
    if not df_ventas.empty:
        df_final = df_final.merge(df_ventas, on="Asesor", how="left")
    else:
        df_final["Comision_Ventas"] = 0.0
    
    if not df_pen_cartera.empty:
        df_final = df_final.merge(df_pen_cartera, on="Asesor", how="left")
    else:
        df_final["Penalizacion_Cartera"] = 0.0
    
    if not df_pen_devol.empty:
        df_final = df_final.merge(df_pen_devol, on="Asesor", how="left")
    else:
        df_final["Penalizacion_Devoluciones"] = 0.0
    
    if not df_reconc.empty:
        df_final = df_final.merge(df_reconc, on="Asesor", how="left")
    else:
        df_final["Comision_Reconciliacion"] = 0.0
    
    # Llenar NaN con 0
    df_final = df_final.fillna(0.0)
    
    # Mostrar Cartera y Devoluciones con signo negativo (para que sea visual que restan)
    df_final["Penalizacion_Cartera"] = -df_final["Penalizacion_Cartera"]
    df_final["Penalizacion_Devoluciones"] = -df_final["Penalizacion_Devoluciones"]
    
    # Calcular comisión final (ahora todas se suman porque cartera/devol ya son negativas)
    df_final["Comision_Final"] = (
        df_final["Comision_Recaudo"]
        + df_final["Comision_Ventas"]
        + df_final["Penalizacion_Cartera"]
        + df_final["Penalizacion_Devoluciones"]
        + df_final["Comision_Reconciliacion"]
    )
    
    # Ordenar por comisión final descendente
    df_final = df_final.sort_values("Comision_Final", ascending=False).reset_index(drop=True)
    
    # Redondear a 2 decimales
    cols_num = ["Comision_Recaudo", "Comision_Ventas", "Penalizacion_Cartera",
                "Penalizacion_Devoluciones", "Comision_Reconciliacion", "Comision_Final"]
    for col in cols_num:
        if col in df_final.columns:
            df_final[col] = df_final[col].round(2)
    
    # Resumen
    resumen = {
        "total_asesores": len(df_final),
        "total_comision_recaudo": df_final["Comision_Recaudo"].sum(),
        "total_comision_ventas": df_final["Comision_Ventas"].sum(),
        "total_penalizacion_cartera": df_final["Penalizacion_Cartera"].sum(),
        "total_penalizacion_devoluciones": df_final["Penalizacion_Devoluciones"].sum(),
        "total_comision_reconciliacion": df_final["Comision_Reconciliacion"].sum(),
        "total_comision_final": df_final["Comision_Final"].sum(),
        "fases_ejecutadas": fases_a_ejecutar,
        "validaciones_resumen": validaciones.resumen(),
    }
    
    return {
        "comisiones_finales": df_final,
        "auditoria": auditoria.obtener_dataframe(),
        "validaciones": validaciones.obtener_dataframe(),
        "resumen": resumen,
    }


def _resultado_vacio(validaciones, auditoria):
    return {
        "comisiones_finales": pd.DataFrame(),
        "auditoria": auditoria.obtener_dataframe(),
        "validaciones": validaciones.obtener_dataframe(),
        "resumen": {"error": True},
    }


def generar_excel_salida(resultado: dict) -> dict:
    """
    Genera los 3 archivos Excel como bytes.
    
    Returns:
        dict con: comisiones_bytes, auditoria_bytes, validaciones_bytes
    """
    outputs = {}
    
    # 1. Comisiones Finales
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="xlsxwriter") as writer:
        df = resultado["comisiones_finales"]
        if not df.empty:
            df.to_excel(writer, sheet_name="Comisiones", index=False)
            
            wb = writer.book
            ws = writer.sheets["Comisiones"]
            
            # Formato moneda
            fmt_money = wb.add_format({"num_format": "#,##0.00", "align": "right"})
            fmt_header = wb.add_format({
                "bold": True, "bg_color": "#1B4F72", "font_color": "white",
                "align": "center", "border": 1
            })
            
            for col_num, col_name in enumerate(df.columns):
                ws.write(0, col_num, col_name, fmt_header)
                if col_num > 0:
                    ws.set_column(col_num, col_num, 22, fmt_money)
                else:
                    ws.set_column(col_num, col_num, 30)
    
    outputs["comisiones_bytes"] = buf.getvalue()
    
    # 2. Auditoría
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="xlsxwriter") as writer:
        df = resultado["auditoria"]
        if not df.empty:
            df.to_excel(writer, sheet_name="Auditoria", index=False)
        else:
            pd.DataFrame({"Info": ["Sin registros de auditoría"]}).to_excel(
                writer, sheet_name="Auditoria", index=False)
    outputs["auditoria_bytes"] = buf.getvalue()
    
    # 3. Validaciones
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="xlsxwriter") as writer:
        df = resultado["validaciones"]
        if not df.empty:
            df.to_excel(writer, sheet_name="Validaciones", index=False)
        else:
            pd.DataFrame({"Info": ["Sin validaciones"]}).to_excel(
                writer, sheet_name="Validaciones", index=False)
    outputs["validaciones_bytes"] = buf.getvalue()
    
    return outputs


def generar_validaciones_por_asesor(resultados_por_mes: dict) -> dict:
    """
    Genera un archivo Excel por asesor con una pestaña por mes.
    
    Args:
        resultados_por_mes: {"Enero": resultado_dict, "Febrero": resultado_dict, ...}
    
    Returns:
        dict con: {nombre_asesor: bytes_del_excel}
    """
    # Recopilar todos los asesores de todos los meses
    todos_asesores = set()
    for mes, resultado in resultados_por_mes.items():
        df_aud = resultado["auditoria"]
        if not df_aud.empty:
            col_asesor_aud = "asesor" if "asesor" in df_aud.columns else "Asesor"
            todos_asesores.update(df_aud[col_asesor_aud].unique())
        df_com = resultado["comisiones_finales"]
        if not df_com.empty:
            col_asesor_com = "Asesor" if "Asesor" in df_com.columns else "asesor"
            todos_asesores.update(df_com[col_asesor_com].tolist())
    
    archivos = {}
    
    for asesor in sorted(todos_asesores):
        buf = BytesIO()
        with pd.ExcelWriter(buf, engine="xlsxwriter") as writer:
            wb = writer.book
            fmt_money = wb.add_format({"num_format": "#,##0.00", "align": "right"})
            fmt_header = wb.add_format({
                "bold": True, "bg_color": "#1B4F72", "font_color": "white",
                "align": "center", "border": 1
            })
            fmt_total_label = wb.add_format({"bold": True, "align": "right"})
            fmt_total_val = wb.add_format({"bold": True, "num_format": "#,##0.00",
                                           "align": "right", "top": 1})
            
            for mes, resultado in resultados_por_mes.items():
                df_aud = resultado["auditoria"]
                df_com = resultado["comisiones_finales"]
                
                # Filtrar auditoría del asesor (manejar mayúsculas)
                col_asesor_aud = "asesor" if "asesor" in df_aud.columns else "Asesor" if "Asesor" in df_aud.columns else None
                if col_asesor_aud and not df_aud.empty:
                    df_asesor = df_aud[df_aud[col_asesor_aud] == asesor].copy()
                else:
                    df_asesor = pd.DataFrame()
                
                # Columnas para mostrar
                cols_map = {
                    "fase": "Fase", "numero_documento": "No. Documento",
                    "codigo_cliente": "Código Cliente", "nombre_cliente": "Nombre Cliente",
                    "tipo_cliente": "Tipo Cliente", "base_valor": "Base Valor",
                    "porcentaje": "% Comisión", "valor_calculado": "Valor Comisión",
                    "tipo_operacion": "Tipo Operación"
                }
                
                if not df_asesor.empty:
                    cols_disponibles = [c for c in cols_map.keys() if c in df_asesor.columns]
                    if cols_disponibles:
                        df_mostrar = df_asesor[cols_disponibles].copy()
                        df_mostrar.columns = [cols_map[c] for c in cols_disponibles]
                    else:
                        df_mostrar = pd.DataFrame({"Info": ["Sin movimientos este mes"]})
                else:
                    df_mostrar = pd.DataFrame({"Info": ["Sin movimientos este mes"]})
                
                # Nombre de pestaña (max 31 chars para Excel)
                sheet_name = mes[:31]
                df_mostrar.to_excel(writer, sheet_name=sheet_name, index=False, startrow=0)
                
                ws = writer.sheets[sheet_name]
                
                # Formato headers
                for col_num, col_name in enumerate(df_mostrar.columns):
                    ws.write(0, col_num, col_name, fmt_header)
                
                if not df_asesor.empty:
                    # Formato columnas numéricas
                    ws.set_column(5, 5, 18, fmt_money)  # Base Valor
                    ws.set_column(6, 6, 12)              # % Comisión
                    ws.set_column(7, 7, 18, fmt_money)   # Valor Comisión
                    ws.set_column(0, 0, 25)              # Fase
                    ws.set_column(1, 1, 15)              # No. Documento
                    ws.set_column(2, 2, 20)              # Código Cliente
                    ws.set_column(3, 3, 35)              # Nombre Cliente
                    ws.set_column(4, 4, 18)              # Tipo Cliente
                    ws.set_column(8, 8, 18)              # Tipo Operación
                    
                    # Fila de totales
                    total_row = len(df_mostrar) + 2
                    ws.write(total_row, 6, "TOTAL:", fmt_total_label)
                    
                    # Buscar comisión final del asesor
                    com_final = 0
                    if not df_com.empty:
                        col_a = "Asesor" if "Asesor" in df_com.columns else "asesor"
                        col_f = "Comision_Final" if "Comision_Final" in df_com.columns else "comision_final"
                        if col_a in df_com.columns and col_f in df_com.columns:
                            row_asesor = df_com[df_com[col_a] == asesor]
                            if not row_asesor.empty:
                                com_final = row_asesor.iloc[0][col_f]
                    
                    ws.write(total_row, 7, com_final, fmt_total_val)
        
        archivos[asesor] = buf.getvalue()
    
    return archivos

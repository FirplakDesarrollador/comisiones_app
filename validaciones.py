"""
validaciones.py — Registro de validaciones, alertas y errores durante el procesamiento.
"""

import pandas as pd
from datetime import datetime


class RegistroValidaciones:
    """Acumula todas las validaciones, alertas y errores del procesamiento."""
    
    def __init__(self):
        self.registros = []
    
    def agregar(self, tipo: str, fase: str, detalle: str, 
                asesor: str = "", cliente: str = "", codigo: str = "",
                fila: int = 0, archivo: str = "", valor: float = 0.0):
        """
        Agrega un registro de validación.
        
        tipo: 'error' | 'alerta' | 'info' | 'excluido' | 'no_encontrado' | 'conflicto' | 'doble_afectacion'
        """
        self.registros.append({
            "tipo": tipo,
            "fase": fase,
            "archivo_origen": archivo,
            "fila_origen": fila,
            "asesor": asesor,
            "codigo_cliente": codigo,
            "nombre_cliente": cliente,
            "detalle": detalle,
            "valor_involucrado": valor,
            "timestamp": datetime.now().isoformat()
        })
    
    def obtener_dataframe(self) -> pd.DataFrame:
        """Retorna todas las validaciones como DataFrame."""
        if not self.registros:
            return pd.DataFrame(columns=[
                "tipo", "fase", "archivo_origen", "fila_origen",
                "asesor", "codigo_cliente", "nombre_cliente",
                "detalle", "valor_involucrado", "timestamp"
            ])
        return pd.DataFrame(self.registros)
    
    def resumen(self) -> dict:
        """Retorna conteo por tipo de validación."""
        df = self.obtener_dataframe()
        if df.empty:
            return {}
        return df["tipo"].value_counts().to_dict()
    
    def tiene_errores(self) -> bool:
        return any(r["tipo"] == "error" for r in self.registros)
    
    def total(self) -> int:
        return len(self.registros)


class RegistroAuditoria:
    """Acumula el detalle de cada operación para respaldo auditable."""
    
    def __init__(self):
        self.registros = []
    
    def agregar(self, fase: str, archivo: str, fila: int,
                asesor: str, codigo_cliente: str, nombre_cliente: str,
                tipo_cliente: str, base_valor: float, porcentaje: float,
                valor_calculado: float, tipo_operacion: str,
                metodo_clasificacion: str = "", observaciones: str = "",
                numero_documento: str = ""):
        self.registros.append({
            "fase": fase,
            "archivo_origen": archivo,
            "fila_origen": fila,
            "numero_documento": numero_documento,
            "asesor": asesor,
            "codigo_cliente": codigo_cliente,
            "nombre_cliente": nombre_cliente,
            "tipo_cliente": tipo_cliente,
            "base_valor": base_valor,
            "porcentaje": porcentaje,
            "valor_calculado": valor_calculado,
            "tipo_operacion": tipo_operacion,
            "metodo_clasificacion": metodo_clasificacion,
            "observaciones": observaciones,
        })
    
    def obtener_dataframe(self) -> pd.DataFrame:
        if not self.registros:
            return pd.DataFrame(columns=[
                "fase", "archivo_origen", "fila_origen", "numero_documento",
                "asesor", "codigo_cliente", "nombre_cliente", "tipo_cliente",
                "base_valor", "porcentaje", "valor_calculado",
                "tipo_operacion", "metodo_clasificacion", "observaciones"
            ])
        return pd.DataFrame(self.registros)

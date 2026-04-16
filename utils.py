"""
utils.py — Funciones utilitarias: normalización, clasificación de clientes, matching de asesores.
"""

import unicodedata
import re
import pandas as pd


# =============================================================================
# NORMALIZACIÓN DE TEXTO
# =============================================================================

def normalizar_texto(texto: str) -> str:
    """Normaliza texto: quita tildes, espacios extra, pasa a minúsculas."""
    if not isinstance(texto, str):
        return ""
    texto = texto.strip()
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    texto = re.sub(r"\s+", " ", texto)
    return texto.lower().strip()


# =============================================================================
# TABLA DE HOMOLOGACIÓN DE NOMBRES
# =============================================================================

# Mapeo de nombre en archivos → nombre en tabla de comisiones
# Esto resuelve diferencias de ortografía entre el ERP y la tabla de Claudia
HOMOLOGACION_ASESORES = {
    "johana coronado": "johanna coronado",
    "martha giraldo": "marta giraldo",
    "yaneth rojas": "yaneht rojas",
    "luz maria echeverri cano": "luz maria echeverry",
    "blanca ordonez ramirez": "blanca ordonez",
    "natalia gomez usme": "natalia gomez usme",
    "juan diego giraldo": "juan diego giraldo",
    "hernando tovar mendoza": "hernando tovar mendoza",
}


def normalizar_asesor(nombre: str) -> str:
    """Normaliza nombre de asesor para matching con tabla de comisiones."""
    norm = normalizar_texto(nombre)
    # Aplicar homologación
    if norm in HOMOLOGACION_ASESORES:
        norm = HOMOLOGACION_ASESORES[norm]
    return norm


# =============================================================================
# CLASIFICACIÓN DE CLIENTES
# =============================================================================

# Excepciones exactas por prefijo de código
EXCEPCIONES_CODIGO = {
    "CN800242106": "sodimac",
    "CN860032550": "alfagres",
}


def clasificar_cliente(codigo: str, nombre: str = "") -> dict:
    """
    Clasifica un cliente por código y nombre.
    
    Retorna dict con:
        tipo: 'cliente nacional' | 'cliente internacional' | 'sodimac' | 'alfagres' | 'no_clasificado'
        metodo: cómo se clasificó
        conflicto: si hay contradicción entre código y nombre
    """
    codigo = str(codigo or "").strip()
    nombre_norm = normalizar_texto(nombre)
    
    resultado = {
        "tipo": "no_clasificado",
        "metodo": "",
        "conflicto": False,
        "detalle_conflicto": ""
    }
    
    # Paso 1: Excepciones exactas por código (máxima prioridad)
    for prefijo, tipo in EXCEPCIONES_CODIGO.items():
        if codigo.startswith(prefijo):
            resultado["tipo"] = tipo
            resultado["metodo"] = f"excepcion_codigo:{prefijo}"
            
            # Verificar coherencia con nombre
            if tipo == "sodimac" and "sodimac" not in nombre_norm:
                resultado["conflicto"] = True
                resultado["detalle_conflicto"] = f"Código={tipo} pero nombre='{nombre}'"
            if tipo == "alfagres" and "alfagres" not in nombre_norm:
                resultado["conflicto"] = True
                resultado["detalle_conflicto"] = f"Código={tipo} pero nombre='{nombre}'"
            
            return resultado
    
    # Paso 2: Detectar por nombre (Sodimac / Alfagres)
    es_sodimac_nombre = "sodimac" in nombre_norm
    es_alfagres_nombre = bool(re.search(r"alfagres", nombre_norm))
    
    if es_sodimac_nombre:
        resultado["tipo"] = "sodimac"
        resultado["metodo"] = "nombre_contiene_sodimac"
        return resultado
    
    if es_alfagres_nombre:
        resultado["tipo"] = "alfagres"
        resultado["metodo"] = "nombre_contiene_alfagres"
        return resultado
    
    # Paso 3: Clasificar por prefijo de código
    if codigo.startswith("CE"):
        resultado["tipo"] = "cliente internacional"
        resultado["metodo"] = "prefijo_CE"
    elif codigo.startswith("CN"):
        resultado["tipo"] = "cliente nacional"
        resultado["metodo"] = "prefijo_CN"
    elif codigo.startswith("AC"):
        resultado["tipo"] = "cliente nacional"
        resultado["metodo"] = "prefijo_AC_como_nacional"
    elif codigo.startswith("PE"):
        resultado["tipo"] = "cliente internacional"
        resultado["metodo"] = "prefijo_PE_como_internacional"
    elif codigo.startswith("EM"):
        resultado["tipo"] = "cliente nacional"
        resultado["metodo"] = "prefijo_EM_como_nacional"
    else:
        resultado["tipo"] = "no_clasificado"
        resultado["metodo"] = f"prefijo_desconocido:{codigo[:2]}"
    
    return resultado


# =============================================================================
# MATCHING DE ASESORES CON TABLA DE COMISIONES
# =============================================================================

def construir_mapa_asesores(tabla_comisiones: pd.DataFrame) -> dict:
    """
    Construye un diccionario normalizado de asesores y sus comisiones.
    
    Retorna: {
        asesor_norm: {
            tipo_norm: {'comision': float, 'base': str},
            ...
            '_codigos': {codigo: {'tipo': str, 'comision': float, 'base': str}}  # excepciones por código
        }
    }
    """
    mapa = {}
    
    # Detectar si existe columna de código
    col_codigo = None
    for c in tabla_comisiones.columns:
        if "codigo" in str(c).lower() and "deudor" in str(c).lower():
            col_codigo = c
            break
    
    for _, row in tabla_comisiones.iterrows():
        asesor = normalizar_asesor(str(row.get("Asesor", "")))
        tipo = normalizar_texto(str(row.get("Tipo de Cliente", "")))
        comision = row.get("Comision", 0)
        base = str(row.get("Base comision", "")).strip()
        codigo = str(row.get(col_codigo, "")).strip() if col_codigo else ""
        
        if not asesor:
            continue
        
        comision = normalizar_porcentaje(comision)
        
        if asesor not in mapa:
            mapa[asesor] = {}
        
        if codigo and codigo != "" and codigo != "nan" and codigo != "None":
            # Excepción por código específico
            if "_codigos" not in mapa[asesor]:
                mapa[asesor]["_codigos"] = {}
            mapa[asesor]["_codigos"][codigo] = {
                "tipo": tipo, "comision": comision, "base": base
            }
        else:
            # Tarifa general por tipo
            if tipo not in mapa[asesor]:
                mapa[asesor][tipo] = {"comision": comision, "base": base}
    
    return mapa


def buscar_comision(mapa_asesores: dict, asesor: str, tipo_cliente: str, codigo_cliente: str = "") -> dict:
    """
    Busca la comisión para un asesor y tipo de cliente.
    Si hay una excepción por código específico, tiene prioridad.
    """
    asesor_norm = normalizar_asesor(asesor)
    tipo_norm = normalizar_texto(tipo_cliente)
    codigo = str(codigo_cliente or "").strip()
    
    resultado = {
        "encontrado": False,
        "comision": 0.0,
        "base": "",
        "asesor_match": "",
        "tipo_match": "",
        "metodo_match": ""
    }
    
    # Paso 0: Buscar excepción por código específico
    if codigo:
        # Buscar en match exacto
        if asesor_norm in mapa_asesores:
            codigos = mapa_asesores[asesor_norm].get("_codigos", {})
            if codigo in codigos:
                data = codigos[codigo]
                resultado["encontrado"] = True
                resultado["comision"] = data["comision"]
                resultado["base"] = data["base"]
                resultado["asesor_match"] = asesor_norm
                resultado["tipo_match"] = data["tipo"]
                resultado["metodo_match"] = f"codigo_especifico:{codigo}"
                return resultado
        
        # Buscar en match parcial/similitud
        for asesor_tabla in mapa_asesores:
            if asesor_norm in asesor_tabla or asesor_tabla in asesor_norm:
                codigos = mapa_asesores[asesor_tabla].get("_codigos", {})
                if codigo in codigos:
                    data = codigos[codigo]
                    resultado["encontrado"] = True
                    resultado["comision"] = data["comision"]
                    resultado["base"] = data["base"]
                    resultado["asesor_match"] = asesor_tabla
                    resultado["tipo_match"] = data["tipo"]
                    resultado["metodo_match"] = f"codigo_especifico:{codigo}"
                    return resultado
    
    # Match exacto normalizado
    if asesor_norm in mapa_asesores:
        if tipo_norm in mapa_asesores[asesor_norm]:
            data = mapa_asesores[asesor_norm][tipo_norm]
            resultado["encontrado"] = True
            resultado["comision"] = data["comision"]
            resultado["base"] = data["base"]
            resultado["asesor_match"] = asesor_norm
            resultado["tipo_match"] = tipo_norm
            resultado["metodo_match"] = "exacto"
            return resultado
    
    # Match parcial: buscar si el asesor está contenido en alguna clave
    for asesor_tabla in mapa_asesores:
        if asesor_norm in asesor_tabla or asesor_tabla in asesor_norm:
            if tipo_norm in mapa_asesores[asesor_tabla]:
                data = mapa_asesores[asesor_tabla][tipo_norm]
                resultado["encontrado"] = True
                resultado["comision"] = data["comision"]
                resultado["base"] = data["base"]
                resultado["asesor_match"] = asesor_tabla
                resultado["tipo_match"] = tipo_norm
                resultado["metodo_match"] = "parcial"
                return resultado
    
    # Match por similitud: comparar tokens (nombres/apellidos)
    tokens_asesor = set(asesor_norm.split())
    mejor_score = 0
    mejor_match = None
    
    for asesor_tabla in mapa_asesores:
        tokens_tabla = set(asesor_tabla.split())
        # Contar tokens que coinciden
        comunes = tokens_asesor & tokens_tabla
        if len(comunes) >= 2:  # Al menos 2 tokens en común (nombre + apellido)
            score = len(comunes) / max(len(tokens_asesor), len(tokens_tabla))
            if score > mejor_score:
                mejor_score = score
                mejor_match = asesor_tabla
    
    if mejor_match and tipo_norm in mapa_asesores[mejor_match]:
        data = mapa_asesores[mejor_match][tipo_norm]
        resultado["encontrado"] = True
        resultado["comision"] = data["comision"]
        resultado["base"] = data["base"]
        resultado["asesor_match"] = mejor_match
        resultado["tipo_match"] = tipo_norm
        resultado["metodo_match"] = f"similitud_tokens({mejor_score:.0%})"
        return resultado
    
    return resultado


def normalizar_porcentaje(valor) -> float:
    """Convierte porcentajes en cualquier formato a decimal."""
    if valor is None:
        return 0.0
    
    if isinstance(valor, (int, float)):
        if valor > 1:
            return valor / 100.0
        return float(valor)
    
    texto = str(valor).strip().replace("%", "").replace(",", ".")
    try:
        num = float(texto)
        if num > 1:
            return num / 100.0
        return num
    except ValueError:
        return 0.0


# =============================================================================
# ASESORES EXCLUIDOS (no generan comisión)
# =============================================================================

ASESORES_EXCLUIDOS = {
    normalizar_texto(x) for x in [
        "Firplak",
        "-Ningún empleado del departamento de ventas-",
        "Servicios",
        "Maria Teresa López",
        "Jorge Lopera",
        "Alejandro Calle Vasquez",
        "Claudia Granada",
        "Juan Fernando Ospina",
        "Medardo Gabriel Hoyos Herrera",
        "Victor Julio Hernandez Gonzalez",
        "Wilmer Andres Gomez Sanchez",
        "Brian Stiven Rua Polo",
        "Diego - APBOG",
        "Monica G - APBOG",
        "Katherine Villegas",
    ]
}


def es_asesor_excluido(asesor: str) -> bool:
    """Verifica si un asesor debe ser excluido del cálculo."""
    return normalizar_asesor(asesor) in ASESORES_EXCLUIDOS


# =============================================================================
# HELPERS PARA LECTURA DE VALORES NUMÉRICOS
# =============================================================================

def leer_numero(valor) -> float:
    """Lee un valor numérico de Excel, manejando formatos con comas y puntos."""
    if valor is None:
        return 0.0
    if isinstance(valor, (int, float)):
        return float(valor)
    texto = str(valor).strip().replace("$", "").replace(" ", "")
    # Formato colombiano: 1.234.567,89 o 1,234,567.89
    if "," in texto and "." in texto:
        if texto.rfind(",") > texto.rfind("."):
            # Formato: 1.234,56 → comma es decimal
            texto = texto.replace(".", "").replace(",", ".")
        else:
            # Formato: 1,234.56 → punto es decimal
            texto = texto.replace(",", "")
    elif "," in texto and "." not in texto:
        # Solo comas: podría ser 1,234 o 1,23
        partes = texto.split(",")
        if len(partes[-1]) <= 2:
            texto = texto.replace(",", ".")
        else:
            texto = texto.replace(",", "")
    
    try:
        return float(texto)
    except ValueError:
        return 0.0


def calcular_base_sin_iva(valor: float, codigo_cliente: str) -> float:
    """
    Calcula la base sin IVA según el tipo de cliente.
    
    - CN (Cliente Nacional): valor / 1.19 (tiene IVA 19%)
    - CE (Cliente Exportación): valor directo (no cobra IVA)
    - Otros: valor / 1.19 (por defecto, tratado como nacional)
    """
    codigo = str(codigo_cliente or "").strip()
    if codigo.startswith("CE"):
        return valor  # Exportación: sin IVA
    return valor / 1.19  # Nacional y otros: quitar IVA

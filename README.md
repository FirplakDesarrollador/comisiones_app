# Calculadora de Comisiones — Firplak

## Descripción
App web para calcular comisiones de asesores comerciales.  
Procesamiento determinístico en Python. Sin IA, sin tokens, sin costos por uso.

---

## OPCIÓN 1: Deploy en Streamlit Cloud (Recomendado)

### Paso 1: Crear repositorio en GitHub
1. Ir a https://github.com/new
2. Nombre: `firplak-comisiones` (privado)
3. Subir TODOS estos archivos:
   ```
   app.py
   calculadora.py
   reglas.py
   validaciones.py
   utils.py
   requirements.txt
   .streamlit/config.toml
   .gitignore
   ```
   **⚠️ NO subir `.streamlit/secrets.toml`** (la contraseña va en Streamlit Cloud)

### Paso 2: Conectar Streamlit Cloud
1. Ir a https://share.streamlit.io
2. Iniciar sesión con la cuenta de GitHub de Firplak
3. Click "New app"
4. Seleccionar el repo `firplak-comisiones`
5. Branch: `main`
6. Main file path: `app.py`
7. Click "Deploy"

### Paso 3: Configurar contraseña
1. En Streamlit Cloud, ir a la app desplegada
2. Click en ⚙️ Settings > Secrets
3. Pegar:
   ```toml
   [app]
   password = "SU_CONTRASEÑA_SEGURA"
   ```
4. Save

### Paso 4: Acceder
- URL: `https://firplak-comisiones.streamlit.app` (o el nombre que elijan)
- Claudia abre el link, ingresa la contraseña, sube archivos, descarga resultados

---

## OPCIÓN 2: Deploy en Railway ($5/mes)

```bash
# 1. Instalar Railway CLI
npm install -g @railway/cli

# 2. Login
railway login

# 3. Desde la carpeta del proyecto
railway init
railway up

# 4. Configurar variable de entorno para contraseña
railway variables set APP_PASSWORD=su_contraseña
```

---

## OPCIÓN 3: Ejecutar localmente

```bash
pip install -r requirements.txt
streamlit run app.py
```

Se abre en `http://localhost:8501`. Contraseña default: `firplak2026`

---

## OPCIÓN 4: Docker (servidor propio)

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir -r requirements.txt
EXPOSE 8501
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
```

```bash
docker build -t firplak-comisiones .
docker run -p 8501:8501 firplak-comisiones
```

---

## Para Esteban: Migración a Vercel (futuro)

Si quieren migrar a la infraestructura de Vercel que ya pagan:

### Arquitectura necesaria:
```
Frontend (Vercel)          Backend (Railway/Render/AWS Lambda)
Next.js o React    ←→     FastAPI (Python)
Upload + UI                calculadora.py, reglas.py, utils.py
```

### Qué se reutiliza al 100%:
- `calculadora.py` — orquestador
- `reglas.py` — las 5 fases de cálculo
- `utils.py` — normalización, clasificación
- `validaciones.py` — registro de errores

### Qué hay que reescribir:
- `app.py` → se reemplaza por una API FastAPI:
  ```python
  from fastapi import FastAPI, UploadFile
  from calculadora import ejecutar_calculo
  
  app = FastAPI()
  
  @app.post("/calcular")
  async def calcular(query_base: UploadFile, ventas: UploadFile, ...):
      df_query = pd.read_excel(query_base.file)
      resultado = ejecutar_calculo(df_query, ...)
      return resultado
  ```
- Frontend en React/Next.js con formulario de upload

### Estimado de esfuerzo:
- Backend (FastAPI): 1-2 días
- Frontend (React): 3-5 días
- Total: ~1 semana

---

## Estructura del Proyecto

```
comisiones_app/
├── app.py                    # Interfaz Streamlit (la "cara" de la app)
├── calculadora.py            # Orquestador del cálculo
├── reglas.py                 # Reglas de negocio (5 fases)
├── validaciones.py           # Registro de validaciones y auditoría
├── utils.py                  # Normalización, clasificación, matching
├── requirements.txt          # Dependencias Python
├── .streamlit/
│   ├── config.toml          # Tema visual
│   └── secrets.toml         # Contraseña (NO subir a GitHub)
├── .gitignore
└── README.md
```

## Archivos de Entrada (6)

| # | Archivo | Contenido |
|---|---------|-----------|
| 1 | Tabla de comisiones | Asesor + Tipo Cliente + % + Base |
| 2 | Query Base | Recibos de caja (recaudos) |
| 3 | Ventas Netas | Ventas + Notas crédito |
| 4 | Cartera Vencida | Días de atraso + pagos |
| 5 | Devoluciones | Devoluciones del período |
| 6 | Reconciliaciones | Redistribución entre asesores |

## Archivos de Salida (4+)

| Archivo | Contenido |
|---------|-----------|
| comisiones_finales.xlsx | Resumen por asesor |
| respaldo_auditoria.xlsx | Cada operación detallada |
| validaciones.xlsx | Errores, alertas, exclusiones |
| validaciones_asesores_2026.zip | Un Excel por asesor, pestaña por mes |

## Fórmula

```
Comisión Final = Recaudo + Ventas + Cartera(neg) + Devoluciones(neg) + Reconciliaciones(+/-)
```

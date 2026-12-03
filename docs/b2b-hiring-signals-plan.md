# Plan Estratégico y Técnico: Radar B2B de Señales de Contratación (*Hiring Signals / GTM*)

> **Propósito:** Documento de referencia para lanzar en el futuro una línea B2B recurrente reutilizando el motor de ingesta y clasificación de **AutoJob** (`31.019+` ofertas estructuradas), sin contaminar ni complicar la app móvil orientada a candidatos.

---

## 1. Tesis: Por qué B2B complementa a B2C

- **Límite estructural en B2C (candidatos):** cuando una app de búsqueda de empleo funciona bien, el usuario consigue trabajo en 4–8 semanas y cancela su suscripción (*churn* inherente al éxito).
- **Oportunidad en B2B (*Hiring Signals / Go-To-Market*):** cada oferta pública revela un **dolor operativo con presupuesto aprobado hoy**. Agrupar las ofertas por **empresa** (filtrando consultoras/ETTs) convierte el catálogo de AutoJob en un radar recurrente de intención de compra para agencias, consultoras, headhunters y equipos SaaS B2B, con mayor ticket mensual y retención continua.

---

## 2. Regla Arquitectónica: Mismo Motor, Productos Separados

- **No modificar la app móvil de AutoJob (B2C)** para añadir pantallas B2B.
- Reutilizar el pipeline de datos ya existente (~85 % ya construido):
  - `tools/portal_sync.py` + `tools/ats_scan.py`: ingesta diaria de 21 portales y 80+ tableros ATS directos (`seen_jobs.json`, `discovered_at`).
  - `tools/offer_classify.py` + `tools/geo_offers.py`: normalización de ubicación (España/Europa/Remoto), salario, stack técnico, ATS directo y `is_recruiter` (crítico para excluir ETTs/intermediarios).
  - `tools/detect_reposts.py` + `tools/check_posting_live.py`: antigüedad real y verificación de vacantes que siguen abiertas (lo que para un candidato es señal de alerta, para un headhunter es una **vacante atascada con urgencia**).
  - `tools/yc_directory_sync.py` + `tools/contact_verifier.py`: startups YC recién financiadas + dominio, verificación DNS MX, URL de `careers` y cuenta oficial en X.
  - `tools/notifications.py` + `tools/outreach_composer.py`: envío por webhook (Discord/Slack) y exportación CSV saneada contra *formula injection*.

---

## 3. Catálogo de 5 Señales B2B Vendibles

| Señal | Lógica de detección sobre `seen_jobs.json` | Dolor del comprador | Perfil de cliente (ICP) |
| :--- | :--- | :--- | :--- |
| **1. Vacante senior atascada (>21 días)** | `first_seen` > 21 días + `check_posting_live == live` + `is_recruiter == False` | No consiguen cubrir un puesto crítico por su cuenta. | Headhunters tech, boutiques de selección, consultoras *staff augmentation*. |
| **2. *Hiring Spike* (pico de contratación)** | `>= 3` ofertas nuevas de la misma empresa en los últimos `14` días (`discovered_at`). | Crecimiento súbito → cuello de botella en entrevistas, onboarding e IT. | Agencias RPO, SaaS de RRHH/ATS, leasing de portátiles/equipamiento IT. |
| **3. Demanda de stack concreto** | Aparición de `AI/LLM`, `Kubernetes`, `Terraform`, `Data`, `Ciberseguridad`, etc. | Proyecto técnico nuevo con presupuesto activo hoy. | Consultoras cloud/IA, agencias de desarrollo a medida, SaaS DevTools. |
| **4. Expansión a España / Remoto EU** | Empresa extranjera o startup YC abriendo primeros puestos en España (`_is_spain_offer`). | Quieren contratar en España sin entidad local ni estructura fiscal/laboral. | Partners EOR, gestorías internacionales, despachos laborales, oficinas flex. |
| **5. Roles de negocio (ampliación opcional)** | `Contable`, `CFO`, `SDR`, `Head of Sales`, `Legal`, `RRHH` (añadiendo 1–2 fuentes si un cliente lo pide). | Dolor directo en finanzas, ventas o legal. | Asesorías, CFOs fraccionales, agencias outbound/GTM, SaaS de contabilidad/CRM. |

---

## 4. Hoja de Ruta en 4 Fases (Validar antes de programar UI)

### Fase 1 (Semana 1) — Producto "Concierge" (coste €0 en frontend)
- Elegir **1 nicho inicial** donde ya existe volumen limpio: **headhunters tech y consultoras de desarrollo/IA en España**.
- Generar una entrega de muestra en CSV / Google Sheet: **«Top 25–50 empresas tech en España (sin consultoras/ETTs) con puestos de IA/Backend/DevOps abiertos esta semana o >21 días sin cubrir»**.

### Fase 2 (Semana 2) — Prospección directa (30–50 compradores)
- Enviar la muestra gratuita en frío (X, LinkedIn o email) a fundadores de agencias de selección tech y consultoras en España:
  > *"He sacado de mi radar propio las 25 empresas tech en España (sin ETTs) que han abierto puestos de [IA/DevOps/Backend] esta semana o llevan >21 días sin cubrirlos. Te paso el CSV gratis; si te ahorra horas de prospección, te lo envío actualizado cada lunes por 79 €/mes."*
- **Criterio de avance:** pasar a Fase 3 solo cuando `3–5` clientes confirmen interés o paguen el primer mes.

### Fase 3 (Semanas 3–4) — Módulo automatizado ligero (`tools/hiring_signals.py`)
Construir un script independiente (stdlib Python) que se ejecute tras `portal_sync.py`:
1. Filtra `seen_jobs.json` excluyendo `is_recruiter == True` y aplicando criterios del cliente (`country=ES`, `stack`, `min_days_open` o `new_days <= 7`).
2. **Agrupa por empresa** (unidad de venta en B2B) calculando:
   - `company`, `domain`, `city_or_remote`, `active_roles_count`, `new_7d_count`, `stuck_21d_count`, `top_skills`, `signals` (`hiring_spike`, `stuck_senior`, `direct_ats`, `yc_startup`), `sample_roles`, `ats_url`, `mx_verified`, `suggested_hook`.
3. Exporta CSV UTF-8 con BOM saneado contra *CSV formula injection* (`=`, `+`, `-`, `@`) y dispara digest automático por Email / Slack / Discord / Webhook.

### Fase 4 (Mes 2+) — Micro-SaaS con Stripe y Webhooks (Clay / HubSpot / n8n)
Solo cuando existan ingresos recurrentes validados:
- **Freelance / Recruiter (`79–99 €/mes`):** 1 vertical/stack, digest semanal CSV + Email/Slack.
- **Agencia / Equipo GTM (`249–349 €/mes`):** múltiples alertas, webhooks en tiempo real a **Clay / HubSpot / Make / n8n**, detección de vacantes atascadas y *hiring spikes*.
- **Enterprise / API (`599+ €/mes`):** acceso API, histórico y fuentes personalizadas.

---

## 5. Cumplimiento Legal y RGPD (UE / España)
- Comercializar exclusivamente **inteligencia pública a nivel de empresa** (nombre, dominio, vacantes públicas, stack, señales de crecimiento, URL de careers y buzón corporativo público).
- **No vender bases de datos de correos personales privados:** el cliente enriquece contactos individuales en su propia cuenta de LinkedIn Sales Navigator, Apollo o Clay a partir del dominio de empresa entregado.

---

## 6. Prompt rápido para retomarlo en el futuro

```markdown
Lee `docs/b2b-hiring-signals-plan.md` y construye la Fase 3 mínima:
1. Crea `tools/hiring_signals.py` (stdlib) que agrupe `seen_jobs.json` por empresa excluyendo `is_recruiter=True`, detecte las señales (`new_7d`, `stuck_21d`, `hiring_spike`, `direct_ats`, `yc_funded`) y genere un CSV seguro en `reports/hiring_signals_es.csv`.
2. Añade tests unitarios en `tests/test_hiring_signals.py` y genera una primera muestra real con las Top 30 empresas tech en España.
```

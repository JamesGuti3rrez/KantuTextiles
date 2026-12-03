// Dirección del backend (API de generación).
//   ''   = el mismo servidor que entrega esta página (desarrollo local: FastAPI sirve la web en 127.0.0.1:8000).
//   null = no hay backend configurado: la web muestra "generación temporalmente no disponible".
// En el despliegue de Vercel este archivo se regenera con scripts/construir_frontend.py a partir de la
// variable de entorno KANTU_API_URL. Nunca pongas aquí claves ni rutas locales.
window.KANTU_API = '';

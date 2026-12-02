"use strict";

// El access token vive solo en esta variable de módulo: nunca se persiste en
// localStorage, sessionStorage ni cookies.
let accessToken = null;

const formatoCLP = new Intl.NumberFormat("es-CL", {
  style: "currency",
  currency: "CLP",
  maximumFractionDigits: 0,
});

const vistaLogin = document.getElementById("vista-login");
const vistaLiquidaciones = document.getElementById("vista-liquidaciones");
const formLogin = document.getElementById("form-login");
const loginError = document.getElementById("login-error");
const liquidacionesError = document.getElementById("liquidaciones-error");
const tablaBody = document.querySelector("#tabla-liquidaciones tbody");
const btnLogout = document.getElementById("btn-logout");

function mensajePorEstado(status) {
  switch (status) {
    case 400:
      return "Revisa los datos ingresados.";
    case 401:
      return "Usuario, contraseña o código de verificación incorrectos.";
    case 403:
      return "La cuenta requiere configuración adicional. Contacta al administrador.";
    case 502:
      return "No fue posible conectar con el servicio. Intenta nuevamente más tarde.";
    default:
      return "Ocurrió un problema inesperado. Intenta nuevamente.";
  }
}

function mostrarError(elemento, texto) {
  elemento.textContent = texto;
  elemento.hidden = false;
}

function ocultarError(elemento) {
  elemento.hidden = true;
  elemento.textContent = "";
}

function mostrarVistaLiquidaciones() {
  vistaLogin.hidden = true;
  vistaLiquidaciones.hidden = false;
}

function mostrarVistaLogin() {
  vistaLiquidaciones.hidden = true;
  vistaLogin.hidden = false;
  formLogin.reset();
}

async function iniciarSesion(usuario, password, codigoMfa) {
  const respuesta = await fetch("/api/v1/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ usuario, password, codigo_mfa: codigoMfa }),
  });

  if (!respuesta.ok) {
    const error = new Error("login_fallido");
    error.status = respuesta.status;
    throw error;
  }

  return respuesta.json();
}

async function obtenerLiquidaciones() {
  const respuesta = await fetch("/api/v1/liquidaciones", {
    headers: { Authorization: "Bearer " + accessToken },
  });

  if (!respuesta.ok) {
    const error = new Error("liquidaciones_fallidas");
    error.status = respuesta.status;
    throw error;
  }

  return respuesta.json();
}

function claseEstado(estado) {
  switch (estado) {
    case "pagada":
      return "estado-pagada";
    case "pendiente":
      return "estado-pendiente";
    case "rechazada":
      return "estado-rechazada";
    default:
      return "";
  }
}

function renderizarLiquidaciones(liquidaciones) {
  tablaBody.innerHTML = "";

  for (const liq of liquidaciones) {
    const fila = document.createElement("tr");

    const celdaID = document.createElement("td");
    celdaID.textContent = liq.id;

    const celdaGuia = document.createElement("td");
    celdaGuia.textContent = liq.guia_despacho;

    const celdaMonto = document.createElement("td");
    celdaMonto.textContent = formatoCLP.format(liq.monto_clp);

    const celdaEstado = document.createElement("td");
    celdaEstado.textContent = liq.estado;
    celdaEstado.className = claseEstado(liq.estado);

    const celdaFecha = document.createElement("td");
    celdaFecha.textContent = liq.fecha;

    fila.append(celdaID, celdaGuia, celdaMonto, celdaEstado, celdaFecha);
    tablaBody.appendChild(fila);
  }
}

async function cargarLiquidaciones() {
  ocultarError(liquidacionesError);
  try {
    const liquidaciones = await obtenerLiquidaciones();
    renderizarLiquidaciones(liquidaciones);
  } catch (error) {
    mostrarError(liquidacionesError, mensajePorEstado(error.status));
  }
}

formLogin.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  ocultarError(loginError);

  const usuario = formLogin.usuario.value.trim();
  const password = formLogin.password.value;
  const codigoMfa = formLogin.codigo_mfa.value.trim();

  if (!usuario || !password || !/^\d{6}$/.test(codigoMfa)) {
    mostrarError(loginError, mensajePorEstado(400));
    return;
  }

  const boton = formLogin.querySelector("button[type=submit]");
  boton.disabled = true;

  try {
    const tokens = await iniciarSesion(usuario, password, codigoMfa);
    accessToken = tokens.access_token;
    mostrarVistaLiquidaciones();
    await cargarLiquidaciones();
  } catch (error) {
    mostrarError(loginError, mensajePorEstado(error.status));
  } finally {
    boton.disabled = false;
  }
});

btnLogout.addEventListener("click", () => {
  accessToken = null;
  mostrarVistaLogin();
});

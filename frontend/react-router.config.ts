import type { Config } from "@react-router/dev/config";

export default {
  // La aplicación consume la API desde el navegador (token en localStorage),
  // así que no necesita renderizado en servidor. Se compila como SPA estática
  // para poder desplegarla en Vercel/Netlify/Cloudflare sin funciones de
  // servidor ni el preset de Vercel (que todavía no soporta React Router 8).
  ssr: false,
} satisfies Config;

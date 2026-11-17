/** Every backend call lives under this prefix so it can never collide
 * with an Angular route of the same name (e.g. the SPA's own
 * /projects/:id vs. the API's /projects/:id) -- a reload or direct
 * link to such a route would otherwise hit the dev proxy / nginx's
 * path-based routing and reach the API instead of the Angular app. */
export const API_BASE = '/api';

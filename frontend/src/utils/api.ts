/** Where the backend is. `npm run dev` serves the pages itself, so the backend is separate on :8000.
 *  The built pages are served by the backend, so they call the address they came from. */
export const API = import.meta.env.DEV ? "http://localhost:8000" : ""

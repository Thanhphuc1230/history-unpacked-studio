/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "Segoe UI", "system-ui", "-apple-system", "sans-serif"],
        mono: ["JetBrains Mono", "Cascadia Code", "Consolas", "monospace"],
      },
      colors: {
        paper: "#F7F6F2",
        surface: "#FFFFFF",
        ink: "#1C1917",
        muted: "#78716C",
        line: "#E6E3DC",
        accent: "#C2410C",
        graphite: "#141517",
        "graphite-surface": "#1C1E22",
        "graphite-line": "#2B2E35",
      },
    },
  },
  plugins: [],
};

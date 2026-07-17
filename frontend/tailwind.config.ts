/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        // Ink-wash palette
        page: "#F7F3ED",
        card: "#FCFAF7",
        input: "#EFEAE2",
        primary: "#2D2318",
        secondary: "#6B6358",
        tertiary: "#9B9288",
        "text-primary": "#2D2318",
        "text-secondary": "#6B6358",
        "text-tertiary": "#9B9288",
        accent: "#C43D3D",
        "accent-soft": "#D4956B",
        "quality-high": "#8B3A3A",
        "quality-mid": "#B8956A",
        "quality-low": "#999086",
        border: "#E5E0D8",
        divider: "#EDE8E0",
      },
      fontFamily: {
        display: ['"Noto Serif SC"', '"Source Han Serif SC"', "serif"],
        body: ['"Noto Sans SC"', '"Source Han Sans SC"', "sans-serif"],
        mono: ['"JetBrains Mono"', "monospace"],
        calligraphy: ['"Ma Shan Zheng"', "cursive"],
      },
    },
  },
  plugins: [],
};

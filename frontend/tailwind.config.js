/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', '-apple-system', 'BlinkMacSystemFont', '"Segoe UI"', 'Arial', 'sans-serif'],
      },
      colors: {
        smp: {
          red: '#C03C50',
          yellow: '#F1B84B',
          green: '#18B5C7',
          navy: '#101064',
          dark: '#22223A'
        }
      }
    },
  },
  plugins: [],
}

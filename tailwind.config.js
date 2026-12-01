/** Build: npx -y tailwindcss@3.4.17 -c tailwind.config.js -i assets/css/tw.src.css -o assets/css/app.css --minify */
module.exports = {
  content: ['./index.html'],
  theme: {
    extend: {
      fontFamily: {
        serif: ['"Playfair Display"', 'Georgia', 'serif'],
        sans: ['"Inter"', 'system-ui', 'sans-serif'],
      },
      colors: { paper: '#ffffff', ink: '#111827', muted: '#6b7280', line: '#e5e7eb', accent: '#047857' },
    },
  },
};

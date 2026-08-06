/** Tailwind v4 通过 @tailwindcss/postcss 接入，不再有 tailwind.config.js 里的 content 扫描。 */
const config = {
  plugins: {
    "@tailwindcss/postcss": {},
  },
};

export default config;

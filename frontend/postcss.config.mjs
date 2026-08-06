/** Tailwind v4 plugs in through @tailwindcss/postcss; there is no longer a
 * tailwind.config.js with a content glob to keep in sync. */
const config = {
  plugins: {
    "@tailwindcss/postcss": {},
  },
};

export default config;

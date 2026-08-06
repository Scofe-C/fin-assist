/** @type {import('next').NextConfig} */
const nextConfig = {
  // standalone output: the runtime image needs only .next/standalone plus
  // static, rather than carrying the whole node_modules tree.
  output: "standalone",
  reactStrictMode: true,
  // INTERNAL_API_TOKEN is read server-side only and must never be given a
  // NEXT_PUBLIC_ prefix -- that prefix bundles it into the browser (Block 06).
};

export default nextConfig;

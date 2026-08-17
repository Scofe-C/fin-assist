/** @type {import('next').NextConfig} */
const nextConfig = {
  // standalone output: the runtime image needs only .next/standalone plus
  // static, rather than carrying the whole node_modules tree.
  output: "standalone",
  reactStrictMode: true,
  // INTERNAL_API_TOKEN is read server-side only and must never be given a
  // NEXT_PUBLIC_ prefix -- that prefix bundles it into the browser (Block 06).
  //
  // `next dev` writes frontend/AGENTS.md and frontend/CLAUDE.md unless this is
  // off. A CLAUDE.md inside frontend/ is directory-scoped agent instructions in
  // this repository, so a build tool would be generating project rules nobody
  // wrote -- and the root CLAUDE.md is deliberately a one-line shim onto
  // ARCHITECTURE.md. Turned off rather than gitignored: the file should not exist.
  agentRules: false,
};

export default nextConfig;

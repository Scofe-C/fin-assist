/** @type {import('next').NextConfig} */
const nextConfig = {
  // standalone 产物：runtime 镜像只需要 .next/standalone + static，
  // 不用把 node_modules 整个搬进去。镜像预算 < 200MB（01-infra-scheduling.md §8）。
  output: "standalone",
  reactStrictMode: true,
  // INTERNAL_API_TOKEN 只在服务端读，绝不加 NEXT_PUBLIC_ 前缀——
  // 带那个前缀就会被打进浏览器 bundle（06-frontend.md §1）。
};

export default nextConfig;

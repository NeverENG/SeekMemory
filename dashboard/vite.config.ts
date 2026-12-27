import { createHash } from "node:crypto"
import { resolve } from "node:path"
import { readFileSync } from "node:fs"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// https://vite.dev/config/
export default defineConfig({
  base: "./",
  plugins: [
    {
      name: "dashboard-asset-index",
      apply: "build",
      enforce: "post",
      generateBundle: {
        order: "post",
        handler(_, bundle) {
          const html = bundle["index.html"]
          if (
            html?.type !== "asset" ||
            typeof html.source !== "string" ||
            !html.source.includes("<body>")
          )
            throw new Error("Dashboard 入口不可用")
          // Publish the list atomically with index.html. Base64 keeps the ZIP
          // reachability check independent of the filenames in this list.
          const entries = Object.values(bundle)
            .filter((item) => item.fileName.startsWith("assets/"))
            .map((item) => {
              const content = item.type === "chunk" ? item.code : item.source
              return (
                item.fileName +
                " " +
                createHash("sha256").update(content).digest("hex")
              )
            })
            .sort()
          const index = Buffer.from(entries.join("\n")).toString("base64")
          html.source = html.source.replace(
            "<body>",
            '<body data-seekmemory-assets="v1:' + index + '">'
          )
        },
      },
    },
    react(),
    tailwindcss(),
    {
      name: "asset-license-notices",
      generateBundle() {
        // Vite 的许可证报告仅覆盖 JS 依赖，CSS 和字体声明需另行补充。
        const licenses = [
          ["@fontsource-variable/geist", "LICENSE"],
          ["tailwindcss", "LICENSE"],
          ["tw-animate-css", "LICENSE"],
          ["shadcn", "LICENSE.md"],
        ] as const
        this.emitFile({
          type: "asset",
          fileName: "ASSET-LICENSES.txt",
          source:
            licenses
              .map(
                ([name, file]) =>
                  `${name}\n\n${readFileSync(resolve(import.meta.dirname, "node_modules", name, file), "utf8")}`
              )
              .join("\n\n") +
            "\n\n" +
            readFileSync(
              resolve(import.meta.dirname, "src/assets/LICENSES.txt"),
              "utf8"
            ),
        })
      },
    },
  ],
  build: {
    outDir: "../pages/memory",
    emptyOutDir: true,
    license: { fileName: "LICENSES.md" },
  },
  server: {
    host: "127.0.0.1",
    port: 5176,
    strictPort: true,
  },
  resolve: {
    alias: {
      "@": resolve(import.meta.dirname, "./src"),
    },
  },
})

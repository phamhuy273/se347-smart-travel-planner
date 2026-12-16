import { defineConfig } from 'vitest/config';
import tsconfigPaths from 'vite-tsconfig-paths';
import ts from 'typescript';

export default defineConfig({
  plugins: [
    tsconfigPaths(),
    {
      name: 'nestjs-decorator-metadata',
      enforce: 'pre',
      transform(source, id) {
        if (!/[\\/]src[\\/].+\.ts$/.test(id) || id.includes('/node_modules/')) return;
        const result = ts.transpileModule(source, {
          fileName: id,
          compilerOptions: {
            module: ts.ModuleKind.ESNext,
            target: ts.ScriptTarget.ES2021,
            experimentalDecorators: true,
            emitDecoratorMetadata: true,
            sourceMap: true,
          },
        });
        return { code: result.outputText, map: result.sourceMapText };
      },
    },
  ],
  test: {
    globals: true,
    root: './',
    include: ['**/*.e2e-spec.ts'],
  },
});

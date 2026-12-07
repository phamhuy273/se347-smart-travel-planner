import ts from 'typescript';
import { defineConfig } from 'vitest/config';
import tsconfigPaths from 'vite-tsconfig-paths';

export default defineConfig({
  plugins: [
    tsconfigPaths(),
    {
      name: 'nest-decorator-metadata',
      enforce: 'pre',
      transform(source, id) {
        const path = id.replaceAll('\\', '/');
        if (
          !path.includes('/src/') ||
          path.includes('/node_modules/') ||
          !path.endsWith('.ts')
        ) {
          return;
        }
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

import { readFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { resolve as resolvePath } from 'node:path';
import type { LoadHook, ResolveHook } from 'node:module';
import ts from 'typescript';

const projectRoot = fileURLToPath(new URL('../../', import.meta.url));

export const resolve: ResolveHook = async (specifier, context, nextResolve) => {
  let candidate: string | undefined;
  if (specifier.startsWith('@/')) {
    candidate = resolvePath(projectRoot, 'src', specifier.slice(2));
  } else if (
    specifier.startsWith('.') &&
    context.parentURL?.startsWith('file:')
  ) {
    candidate = fileURLToPath(new URL(specifier, context.parentURL));
  }
  if (candidate) {
    for (const suffix of ['', '.ts', '.tsx', '/index.ts', '/index.tsx']) {
      const filename = candidate + suffix;
      if (existsSync(filename) && /\.tsx?$/.test(filename)) {
        return { url: pathToFileURL(filename).href, shortCircuit: true };
      }
    }
  }
  return nextResolve(specifier, context);
};

export const load: LoadHook = async (url, context, nextLoad) => {
  if (url.startsWith('file:') && /\.tsx?$/.test(url)) {
    const filename = fileURLToPath(url);
    const source = await readFile(filename, 'utf8');
    return {
      format: 'module',
      source: ts.transpileModule(source, {
        fileName: filename,
        compilerOptions: {
          target: ts.ScriptTarget.ES2022,
          module: ts.ModuleKind.ESNext,
          jsx: ts.JsxEmit.ReactJSX,
        },
      }).outputText,
      shortCircuit: true,
    };
  }
  return nextLoad(url, context);
};

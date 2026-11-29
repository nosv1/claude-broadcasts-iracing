// ESLint for the overlay page: the hub's standard (eslint-standard.mjs, a copy of nosv1/nosv1's) plus its
// type-aware promise checks. Run with --max-warnings 0.
import globals from 'globals';
import tseslint from 'typescript-eslint';
import { linterOptions, standardRules, typeAwareRules } from './eslint-standard.mjs';

export default [
  { ignores: ['**/node_modules/**', '.venv/**', 'docs/**'] },
  {
    files: ['overlay/**/*.js'],
    linterOptions,
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: 'script',
      globals: globals.browser,
      parser: tseslint.parser,
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname },
    },
    plugins: { '@typescript-eslint': tseslint.plugin },
    rules: { ...standardRules, ...typeAwareRules },
  },
  {
    files: ['streamdeck/**/bin/*.js'],
    linterOptions,
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: 'commonjs',
      globals: globals.node,
      parser: tseslint.parser,
      // CommonJS: the file's top level is the module's scope, not the global one.
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname, ecmaFeatures: { globalReturn: true } },
    },
    plugins: { '@typescript-eslint': tseslint.plugin },
    rules: { ...standardRules, ...typeAwareRules },
  },
  {
    files: ['eslint.config.mjs', 'eslint-standard.mjs'],
    linterOptions,
    languageOptions: { ecmaVersion: 2022, sourceType: 'module', globals: globals.node },
    rules: standardRules,
  },
];

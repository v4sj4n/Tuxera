import js from '@eslint/js';

export default [
    js.configs.recommended,
    {
        languageOptions: {
            globals: Object.fromEntries(
                ['global', 'console', 'print', 'printerr', 'imports'].map(name => [name, 'readonly'])),
        },
        rules: {
            'no-unused-vars': ['error', {argsIgnorePattern: '^_', varsIgnorePattern: '^_'}],
            'eqeqeq': 'error',
            'prefer-const': 'error',
            'quotes': ['error', 'single', {avoidEscape: true, allowTemplateLiterals: true}],
            'semi': 'error',
            'indent': 'off',
        },
    },
];

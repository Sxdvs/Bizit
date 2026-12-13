import { defineConfig } from 'vite';

export default defineConfig({
    base: '/static/build/',
    publicDir: false,
    build: {
        outDir: 'app/static/build',
        emptyOutDir: true,
        manifest: 'manifest.json',
        rollupOptions: { input: 'app/static/app.js' },
    },
});

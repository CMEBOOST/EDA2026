const defaultTheme = require('tailwindcss/defaultTheme')


module.exports = {
    content: [
        // Templates within theme app (e.g. base.html)
        '../templates/**/*.html',
        // Templates in other apps
        '../../templates/**/*.html',
        // Ignore files in node_modules
        '!../../**/node_modules',
        // Include JavaScript files that might contain Tailwind CSS classes
        '../../**/*.js',
        // Include Python files that might contain Tailwind CSS classes
        '../../**/*.py'
    ],
    content: ['./templates/**/*.html', './**/templates/**/*.html'],

  theme: {
    extend: {
      fontFamily: {
        sans: ['"IBM Plex Sans Thai"', ...defaultTheme.fontFamily.sans],
        plex: ['"IBM Plex Sans Thai"', 'sans-serif'],
      },
    },
  },
}
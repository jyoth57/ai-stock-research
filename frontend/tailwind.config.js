/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        bg: {
          DEFAULT: 'rgb(var(--bg-rgb) / <alpha-value>)',
          100: 'rgb(var(--bg-100-rgb) / <alpha-value>)',
          200: 'rgb(var(--bg-200-rgb) / <alpha-value>)',
          300: 'rgb(var(--bg-300-rgb) / <alpha-value>)',
        },
        surface: {
          DEFAULT: 'rgb(var(--surface-rgb) / <alpha-value>)',
          card: 'rgb(var(--surface-card-rgb) / <alpha-value>)',
          hover: 'rgb(var(--surface-hover-rgb) / <alpha-value>)',
        },
        border: {
          DEFAULT: 'rgb(var(--border-rgb) / <alpha-value>)',
          bright: 'rgb(var(--border-bright-rgb) / <alpha-value>)',
        },
        accent: {
          DEFAULT: 'rgb(var(--accent-rgb) / <alpha-value>)',
          dim: 'rgb(var(--accent-rgb) / 0.15)',
          glow: 'rgb(var(--accent-rgb) / 0.3)',
          ink: 'var(--accent-ink)',
        },
        bull: { DEFAULT: 'rgb(var(--bull-rgb) / <alpha-value>)', dim: 'rgb(var(--bull-rgb) / 0.15)' },
        bear: { DEFAULT: 'rgb(var(--bear-rgb) / <alpha-value>)', dim: 'rgb(var(--bear-rgb) / 0.15)' },
        gold: { DEFAULT: 'rgb(var(--gold-rgb) / <alpha-value>)', dim: 'rgb(var(--gold-rgb) / 0.15)' },
        text: {
          primary: 'rgb(var(--text-primary-rgb) / <alpha-value>)',
          secondary: 'rgb(var(--text-secondary-rgb) / <alpha-value>)',
          muted: 'rgb(var(--text-muted-rgb) / <alpha-value>)',
        },
      },
      fontFamily: {
        mono: ['"JetBrains Mono"', '"Fira Code"', 'monospace'],
        sans: ['"Inter"', 'system-ui', 'sans-serif'],
      },
      backdropBlur: { xs: '2px' },
      animation: {
        'fade-in':    'fadeIn 0.2s ease-out',
        'slide-up':   'slideUp 0.3s ease-out',
        'slide-in':   'slideIn 0.25s ease-out',
        'pulse-slow': 'pulse 3s infinite',
        'glow':       'glow 2s ease-in-out infinite alternate',
      },
      keyframes: {
        fadeIn:  { from: { opacity: '0' },                              to: { opacity: '1' } },
        slideUp: { from: { opacity: '0', transform: 'translateY(8px)' }, to: { opacity: '1', transform: 'translateY(0)' } },
        slideIn: { from: { opacity: '0', transform: 'translateX(-8px)' },to: { opacity: '1', transform: 'translateX(0)' } },
        glow:    { from: { boxShadow: '0 0 5px rgb(var(--accent-rgb) / 0.2)' }, to: { boxShadow: '0 0 20px rgb(var(--accent-rgb) / 0.5)' } },
      },
      boxShadow: {
        glass: '0 4px 24px rgba(0,0,0,0.4), inset 0 1px 0 rgba(255,255,255,0.06)',
        panel: '0 0 0 1px rgba(255,255,255,0.07), 0 8px 32px rgba(0,0,0,0.5)',
        accent: '0 0 20px rgb(var(--accent-rgb) / 0.25)',
      },
    },
  },
  plugins: [],
}

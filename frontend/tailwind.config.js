/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    './src/app/**/*.{js,jsx,ts,tsx}',
    './src/components/**/*.{js,jsx,ts,tsx}',
    './src/**/*.{js,jsx,ts,tsx}',
  ],
  presets: [require('nativewind/preset')],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        brand: {
          50: '#EEF4FF',
          100: '#E0EAFF',
          200: '#C7D7FE',
          300: '#A4BCFD',
          400: '#8098F9',
          500: '#6172F3',
          600: '#444CE7',
          700: '#3538CD',
          800: '#2D31A6',
          900: '#2D3282',
          950: '#1B1F5E',
        },
        accent: {
          300: '#67E8F9',
          400: '#22D3EE',
          500: '#06B6D4',
          600: '#0891B2',
        },
        success: '#12B76A',
        warning: '#F79009',
        danger: '#F04438',
        youtube: '#FF0033',
        facebook: '#1877F2',
        tiktok: '#FE2C55',
      },
      fontFamily: {
        sans: ['PlusJakartaSans_400Regular'],
        'sans-medium': ['PlusJakartaSans_500Medium'],
        'sans-semi': ['PlusJakartaSans_600SemiBold'],
        'sans-bold': ['PlusJakartaSans_700Bold'],
        'sans-xbold': ['PlusJakartaSans_800ExtraBold'],
      },
      fontSize: {
        '2xs': ['11px', '15px'],
      },
      spacing: {
        '4.5': '18px',
        '5.5': '22px',
        13: '52px',
        15: '60px',
        18: '72px',
        22: '88px',
      },
      borderRadius: {
        card: '24px',
        'card-lg': '28px',
        input: '16px',
        chip: '12px',
        pill: '999px',
      },
      minHeight: {
        12: '48px',
        13: '52px',
      },
    },
  },
  plugins: [],
};

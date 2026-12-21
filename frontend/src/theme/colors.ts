/**
 * Raw color values for APIs that cannot use className (navigators, StatusBar,
 * icon color props, LinearGradient). UI components should use NativeWind classes
 * wherever possible.
 */
export interface Palette {
  background: string;
  surface: string;
  elevated: string;
  text: string;
  muted: string;
  border: string;
  tabBar: string;
  brand: string;
  brandSoft: string;
  danger: string;
  success: string;
  glassBorder: string;
  glassTint: string;
  gradientColors: readonly [string, string, string];
}

export const palette: { light: Palette; dark: Palette } = {
  light: {
    background: '#EEF2FF',
    surface: 'rgba(255, 255, 255, 0.72)',
    elevated: 'rgba(255, 255, 255, 0.85)',
    text: '#0F172A',
    muted: '#64748B',
    border: 'rgba(255, 255, 255, 0.8)',
    tabBar: 'rgba(255, 255, 255, 0.78)',
    brand: '#444CE7',
    brandSoft: '#3538CD',
    danger: '#F04438',
    success: '#12B76A',
    glassBorder: 'rgba(255, 255, 255, 0.82)',
    glassTint: 'rgba(255, 255, 255, 0.62)',
    gradientColors: ['#E0E7FF', '#F8FAFC', '#E0F2FE'],
  },
  dark: {
    background: '#050816',
    surface: 'rgba(15, 23, 42, 0.58)',
    elevated: 'rgba(30, 41, 59, 0.72)',
    text: '#F8FAFC',
    muted: '#94A3B8',
    border: 'rgba(255, 255, 255, 0.14)',
    tabBar: 'rgba(12, 18, 36, 0.76)',
    brand: '#8098F9',
    brandSoft: '#C7D7FE',
    danger: '#F97066',
    success: '#32D583',
    glassBorder: 'rgba(255, 255, 255, 0.14)',
    glassTint: 'rgba(15, 23, 42, 0.55)',
    gradientColors: ['#050816', '#0B1126', '#070B19'],
  },
};

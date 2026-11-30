import { useColorScheme, useWindowDimensions } from 'react-native';

import { colors, layout, radius, spacing, typography, type Colors } from './tokens';

export { colors, layout, radius, spacing, typography };
export type { Colors };

export function useTheme() {
  const scheme = useColorScheme() === 'dark' ? 'dark' : 'light';
  return { scheme, colors: colors[scheme], spacing, radius, typography } as const;
}

/** Layout decisions by window width, so phones, tablets and desktop browsers share one code path. */
export function useLayout() {
  const { width } = useWindowDimensions();
  const wide = width >= layout.wideMinWidth;
  return { wide, chartHeight: wide ? 320 : 200 } as const;
}

/** Centered, width-limited column used by every screen's content. */
export const contentColumn = {
  width: '100%',
  maxWidth: layout.contentMaxWidth,
  alignSelf: 'center',
} as const;

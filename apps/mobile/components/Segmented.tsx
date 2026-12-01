import { Pressable, StyleSheet, Text, View } from 'react-native';

import { useTheme } from '@/theme';

type Props<T extends string> = {
  options: readonly T[];
  value: T;
  onChange: (value: T) => void;
  label: (option: T) => string;
};

/** Compact tab control, e.g. chart ranges or annual/quarterly. */
export function Segmented<T extends string>({ options, value, onChange, label }: Props<T>) {
  const { colors, radius, typography } = useTheme();
  return (
    <View
      accessibilityRole="tablist"
      style={[styles.row, { backgroundColor: colors.surface, borderRadius: radius.md }]}
    >
      {options.map((option) => {
        const selected = option === value;
        return (
          <Pressable
            key={option}
            accessibilityRole="tab"
            accessibilityState={{ selected }}
            onPress={() => onChange(option)}
            style={[
              styles.option,
              { borderRadius: radius.sm },
              selected && { backgroundColor: colors.background },
            ]}
          >
            <Text
              style={[typography.caption, { color: selected ? colors.text : colors.textSecondary }]}
            >
              {label(option)}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', padding: 2, alignSelf: 'flex-start' },
  option: { paddingHorizontal: 12, paddingVertical: 6 },
});

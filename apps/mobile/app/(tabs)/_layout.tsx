import Ionicons from '@expo/vector-icons/Ionicons';
import { Link } from 'expo-router';
import { Tabs } from 'expo-router/js-tabs';
import type { ComponentProps } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, View } from 'react-native';

import { PageHeader } from '@/components/PageHeader';
import { useInbox } from '@/hooks/useNotifications';
import { useLayout, useTheme } from '@/theme';

type IconName = ComponentProps<typeof Ionicons>['name'];

function SettingsButton({ inline = false }: { inline?: boolean }) {
  const { t } = useTranslation();
  const { colors, spacing } = useTheme();
  return (
    <Link href="/settings" asChild>
      <Pressable
        accessibilityLabel={t('settings.title')}
        hitSlop={spacing.sm}
        style={{ marginHorizontal: inline ? 0 : spacing.md }}
      >
        <Ionicons name="settings-outline" size={22} color={colors.text} />
      </Pressable>
    </Link>
  );
}

/** Opens the inbox; the icon fills while something is unread. */
function NotificationsButton({ inline = false }: { inline?: boolean }) {
  const { t } = useTranslation();
  const { colors, spacing } = useTheme();
  const unread = useInbox().data?.unread ?? 0;
  return (
    <Link href="/notifications" asChild>
      <Pressable
        accessibilityLabel={
          unread ? t('notifications.unread', { count: unread }) : t('notifications.open')
        }
        hitSlop={spacing.sm}
        style={{ marginLeft: inline ? 0 : spacing.md }}
      >
        <Ionicons
          name={unread ? 'notifications' : 'notifications-outline'}
          size={22}
          color={colors.text}
        />
      </Pressable>
    </Link>
  );
}

function HeaderButtons({ inline = false }: { inline?: boolean }) {
  const { spacing } = useTheme();
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: inline ? spacing.md : 0 }}>
      <NotificationsButton inline={inline} />
      <SettingsButton inline={inline} />
    </View>
  );
}

export default function TabsLayout() {
  const { t } = useTranslation();
  const { colors } = useTheme();
  const { wide } = useLayout();

  const tab = (title: string, icon: IconName) => ({
    title,
    tabBarIcon: ({ focused, size }: { focused: boolean; size: number }) => (
      <Ionicons name={icon} color={focused ? colors.text : colors.textSecondary} size={size} />
    ),
  });

  return (
    <Tabs
      screenOptions={{
        headerRight: () => <HeaderButtons />,
        ...(wide && {
          header: ({ options }) => (
            <PageHeader title={options.title ?? ''} right={<HeaderButtons inline />} />
          ),
          tabBarStyle: { minWidth: 220, width: 220 },
          tabBarActiveBackgroundColor: colors.surface,
        }),
        headerShadowVisible: false,
        // Sidebar on wide windows, bottom tabs on phones.
        tabBarPosition: wide ? 'left' : 'bottom',
        tabBarVariant: wide ? 'material' : 'uikit',
        tabBarActiveTintColor: colors.text,
        tabBarInactiveTintColor: colors.textSecondary,
      }}
    >
      <Tabs.Screen name="index" options={tab(t('tabs.home'), 'home-outline')} />
      <Tabs.Screen name="research" options={tab(t('tabs.research'), 'search-outline')} />
      <Tabs.Screen name="ai" options={tab(t('tabs.ai'), 'chatbubble-outline')} />
      <Tabs.Screen name="portfolio" options={tab(t('tabs.portfolio'), 'pie-chart-outline')} />
    </Tabs>
  );
}

'use client';

import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
} from '@/components/ui/sidebar';
import { auth } from '@/lib/auth';
import { FileText, LogOut, MapPin, Tag, Tv } from 'lucide-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

const navigationItems = [
  {
    title: 'Content',
    href: '/sunreis',
    icon: FileText,
  },
  {
    title: 'Channels / Sources',
    href: '/sources',
    icon: Tv,
  },
  {
    title: 'Places',
    href: '/places',
    icon: MapPin,
  },
  {
    title: 'Tags',
    href: '/tags',
    icon: Tag,
  },
];

export function AppSidebar() {
  const pathname = usePathname();

  const handleLogout = () => {
    auth.logout();
  };

  return (
    // 접었을 때도 아이콘 줄은 남겨 화면을 바로 옮길 수 있게 한다.
    <Sidebar collapsible="icon">
      <SidebarHeader>
        <div className="flex items-center gap-2 px-2 py-2 group-data-[collapsible=icon]:px-0">
          <svg
            viewBox="0 0 108 108"
            aria-hidden="true"
            className="h-8 w-8 shrink-0 rounded-lg border border-border bg-white"
          >
            <defs>
              <linearGradient id="admin-sidebar-p1" x1="18" y1="24" x2="40" y2="82" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stopColor="#334155" />
                <stop offset="100%" stopColor="#3F4E6A" />
              </linearGradient>
              <linearGradient id="admin-sidebar-p2" x1="43" y1="24" x2="65" y2="82" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stopColor="#415274" />
                <stop offset="100%" stopColor="#4F46E5" />
              </linearGradient>
              <linearGradient id="admin-sidebar-p3" x1="68" y1="24" x2="90" y2="82" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stopColor="#5349E5" />
                <stop offset="100%" stopColor="#6D5CE7" />
              </linearGradient>
              <mask id="admin-sidebar-cut">
                <rect width="108" height="108" fill="#FFFFFF" />
                <path
                  fill="#000000"
                  d="M25.8 55.2 C24.7 54.6 23.4 55.4 23.4 56.6 L23.4 68.4 C23.4 69.6 24.7 70.4 25.8 69.8 L35.4 63.9 C36.5 63.2 36.5 61.8 35.4 61.1 Z"
                />
                <rect x="47.2" y="45.7" width="13.6" height="13.6" rx="3.8" fill="#000000" />
                <circle cx="54.0" cy="52.5" r="3.1" fill="#FFFFFF" />
                <circle cx="57.7" cy="48.8" r="1.0" fill="#FFFFFF" />
                <path
                  fill="#000000"
                  d="M79.1 35.0 Q80.3 43.3 88.1 44.5 Q80.3 45.7 79.1 54.0 Q77.9 45.7 70.1 44.5 Q77.9 43.3 79.1 35.0 Z"
                />
              </mask>
            </defs>
            <g mask="url(#admin-sidebar-cut)">
              <path
                fill="url(#admin-sidebar-p1)"
                d="M18.0 33.2 C18.0 30.6 19.8 28.4 22.3 27.8 L37.0 24.4 C38.5 24.0 39.8 25.1 39.8 26.7 L39.8 75.3 C39.8 76.5 39.0 77.5 37.8 77.8 L22.3 81.4 C19.8 82.0 18.0 80.1 18.0 77.5 Z"
              />
              <path
                fill="url(#admin-sidebar-p2)"
                d="M43.1 26.7 C43.1 25.3 44.4 24.3 45.8 24.6 L62.9 28.1 C64.1 28.4 64.9 29.4 64.9 30.6 L64.9 79.0 C64.9 80.4 63.6 81.4 62.2 81.1 L45.1 77.6 C43.9 77.3 43.1 76.3 43.1 75.1 Z"
              />
              <path
                fill="url(#admin-sidebar-p3)"
                d="M68.2 30.6 C68.2 29.4 69.0 28.4 70.2 28.1 L85.7 24.4 C88.2 23.8 90.0 25.7 90.0 28.3 L90.0 74.7 C90.0 77.3 88.2 79.5 85.7 80.1 L70.9 83.6 C69.4 84.0 68.2 82.8 68.2 81.3 Z"
              />
            </g>
          </svg>
          <div className="flex flex-col group-data-[collapsible=icon]:hidden">
            <span className="text-sm font-semibold">Sunrei Admin</span>
            <span className="text-xs text-muted-foreground">
              Management Portal
            </span>
          </div>
        </div>
      </SidebarHeader>

      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupLabel>Navigation</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              {navigationItems.map((item) => (
                <SidebarMenuItem key={item.href}>
                  <SidebarMenuButton asChild isActive={pathname.startsWith(item.href)} tooltip={item.title}>
                    <Link href={item.href}>
                      <item.icon className="h-4 w-4" />
                      <span>{item.title}</span>
                    </Link>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>

      <SidebarFooter>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton
              tooltip="Logout"
              onClick={handleLogout}
              className="w-full justify-start text-muted-foreground hover:text-foreground"
            >
              <LogOut className="h-4 w-4" />
              <span>Logout</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>

      <SidebarRail />
    </Sidebar>
  );
}

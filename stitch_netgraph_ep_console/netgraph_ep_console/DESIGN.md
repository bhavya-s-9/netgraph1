---
name: Netgraph EP Console
colors:
  surface: '#f9f9f9'
  surface-dim: '#dadada'
  surface-bright: '#f9f9f9'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#f3f3f3'
  surface-container: '#eeeeee'
  surface-container-high: '#e8e8e8'
  surface-container-highest: '#e2e2e2'
  on-surface: '#1a1c1c'
  on-surface-variant: '#584235'
  inverse-surface: '#2f3131'
  inverse-on-surface: '#f1f1f1'
  outline: '#8c7263'
  outline-variant: '#e0c0af'
  surface-tint: '#9a4600'
  primary: '#9a4600'
  on-primary: '#ffffff'
  primary-container: '#ff7900'
  on-primary-container: '#5c2700'
  inverse-primary: '#ffb68c'
  secondary: '#546069'
  on-secondary: '#ffffff'
  secondary-container: '#d5e1ec'
  on-secondary-container: '#58646d'
  tertiary: '#006398'
  on-tertiary: '#ffffff'
  tertiary-container: '#00a8fc'
  on-tertiary-container: '#003a5b'
  error: '#ba1a1a'
  on-error: '#ffffff'
  error-container: '#ffdad6'
  on-error-container: '#93000a'
  primary-fixed: '#ffdbc9'
  primary-fixed-dim: '#ffb68c'
  on-primary-fixed: '#321200'
  on-primary-fixed-variant: '#753400'
  secondary-fixed: '#d8e4ef'
  secondary-fixed-dim: '#bcc8d3'
  on-secondary-fixed: '#111d25'
  on-secondary-fixed-variant: '#3c4851'
  tertiary-fixed: '#cce5ff'
  tertiary-fixed-dim: '#93ccff'
  on-tertiary-fixed: '#001d31'
  on-tertiary-fixed-variant: '#004b73'
  background: '#f9f9f9'
  on-background: '#1a1c1c'
  surface-variant: '#e2e2e2'
typography:
  headline-lg:
    fontFamily: Inter
    fontSize: 24px
    fontWeight: '600'
    lineHeight: 32px
    letterSpacing: -0.02em
  headline-md:
    fontFamily: Inter
    fontSize: 18px
    fontWeight: '600'
    lineHeight: 24px
    letterSpacing: -0.01em
  body-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
  body-sm:
    fontFamily: Inter
    fontSize: 13px
    fontWeight: '400'
    lineHeight: 18px
  label-md:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '600'
    lineHeight: 16px
    letterSpacing: 0.02em
  label-sm:
    fontFamily: Inter
    fontSize: 11px
    fontWeight: '500'
    lineHeight: 14px
    letterSpacing: 0.03em
  mono-data:
    fontFamily: monospace
    fontSize: 12px
    fontWeight: '400'
    lineHeight: 16px
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
spacing:
  container-margin: 24px
  gutter: 16px
  cell-padding-x: 12px
  cell-padding-y: 8px
  stack-compact: 4px
  stack-default: 12px
---

## Brand & Style
The design system for this internal network operations tool is rooted in the identity of Orange Business: professional, reliable, and technically sophisticated. It follows a **Modern Corporate** aesthetic with a "control-room" orientation, prioritizing high information density without sacrificing clarity. 

The interface should evoke a sense of calm authority. By utilizing a systematic layout and a restrained color palette, the UI ensures that critical network alerts and data visualizations remain the focal point. The aesthetic is clean and functional, stripping away unnecessary decorative elements to focus on the speed of data interpretation and decision-making.

## Colors
The color strategy is strictly functional. The **Primary Orange (#ff7900)** is used sparingly for brand presence, primary actions, and active states to maintain its impact. 

- **Surface Tones:** Use a spectrum of cool greys and whites to differentiate nested UI regions. Backgrounds should be #f6f6f6 or pure white to ensure high contrast for data.
- **Status Semantic Colors:** These are the most critical visual cues. Use the defined Green, Amber, and Red for network health indicators. 
- **Subtle States:** For status badges and progress indicators, use the status color at **12% opacity** for the background, paired with a high-contrast (100% opacity) text or icon color to ensure accessibility and professional "wash" effect.

## Typography
This design system utilizes **Inter** for its exceptional legibility at small sizes and high-density environments. 

- **Density:** We utilize 13px and 14px as the primary body sizes to allow for more data on-screen.
- **Timestamps:** Use "label-md" or "label-sm" with high contrast (near-black or deep grey) to ensure absolute timestamps are immediately scannable.
- **Data Attributes:** For IP addresses, MAC addresses, or port numbers, consider a system monospaced font to ensure character alignment and prevent reading errors.
- **Hierarchy:** Use semi-bold (600) weights for headers to clearly delineate sections in complex dashboards.

## Layout & Spacing
The layout is **Desktop-First**, optimized for 1440px and 1920px displays typical of operations centers. It uses a 12-column fluid grid with 16px gutters.

- **Navigation:** A multi-tab top navigation bar allows for persistent context switching between different network segments.
- **Data Density:** Tables should use a "compact" vertical rhythm (8px padding). 
- **Information Grouping:** Elements within a tile or card should follow a tight 4px or 8px spacing rule to keep related metrics visually bonded.
- **Side Panels:** Use collapsible right-hand drawers for detail views to maintain the primary list or map context.

## Elevation & Depth
Depth is used to signify interactivity and separate the dashboard background from the functional "working" surfaces.

- **Tonal Separation:** The primary background uses a subtle grey, while active workspace tiles are pure white.
- **Subtle Shadows:** Use a single, soft elevation level for tiles: `0 1px 3px rgba(0,0,0,0.05), 0 1px 2px rgba(0,0,0,0.03)`. This provides a gentle "lift" without creating visual noise.
- **Borders:** All tiles and input containers must feature a 1px solid border (#e0e0e0) to define structural boundaries in high-density views.

## Shapes
A consistent **8px radius (roundedness: 2)** is applied to tiles, input fields, and chat bubbles to soften the technical nature of the tool while remaining professional. 

- **Badges:** Use a more aggressive 12px or fully rounded pill-shape for status badges to distinguish them from clickable buttons or structural tiles.
- **Consistency:** Interaction states (hover/active) should maintain the same corner radius as their parent container to avoid visual jarring.

## Components
- **Tiles:** White background, 8px radius, 1px border (#e0e0e0), 16px internal padding. Use for metric overviews and modular dashboard widgets.
- **Data Tables:** Row hover states should use a very light grey (#f9f9f9). Borders should be horizontal only to emphasize row-scanning. Headers are sticky and use a light grey background with "label-md" typography.
- **Status Badges:** 12% opacity background of the semantic color. Text color should be the 100% opacity version of the same color for maximum contrast and professional polish.
- **Chat Bubbles:** Used for internal operator logs/notes. 8px radius, aligned to the left (system) or right (user), using the secondary color or light grey background.
- **Buttons:** Primary buttons use #ff7900 with white text. Ghost buttons with 1px borders are preferred for secondary actions to keep the UI light.
- **Input Fields:** 1px border, 8px radius. Use a 12px font size for high-density forms.
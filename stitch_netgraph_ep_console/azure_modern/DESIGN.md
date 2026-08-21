---
name: Azure Modern
colors:
  surface: '#f9f9ff'
  surface-dim: '#d7dae3'
  surface-bright: '#f9f9ff'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#f1f3fc'
  surface-container: '#ebedf7'
  surface-container-high: '#e6e8f1'
  surface-container-highest: '#e0e2eb'
  on-surface: '#181c22'
  on-surface-variant: '#414753'
  inverse-surface: '#2d3037'
  inverse-on-surface: '#eef0fa'
  outline: '#717785'
  outline-variant: '#c1c6d5'
  surface-tint: '#005db8'
  primary: '#005ab4'
  on-primary: '#ffffff'
  primary-container: '#0a73e0'
  on-primary-container: '#fefcff'
  inverse-primary: '#aac7ff'
  secondary: '#465f88'
  on-secondary: '#ffffff'
  secondary-container: '#b6d0ff'
  on-secondary-container: '#3f5881'
  tertiary: '#964400'
  on-tertiary: '#ffffff'
  tertiary-container: '#bd5700'
  on-tertiary-container: '#fffbff'
  error: '#ba1a1a'
  on-error: '#ffffff'
  error-container: '#ffdad6'
  on-error-container: '#93000a'
  primary-fixed: '#d6e3ff'
  primary-fixed-dim: '#aac7ff'
  on-primary-fixed: '#001b3e'
  on-primary-fixed-variant: '#00458d'
  secondary-fixed: '#d6e3ff'
  secondary-fixed-dim: '#aec7f7'
  on-secondary-fixed: '#001b3d'
  on-secondary-fixed-variant: '#2d476f'
  tertiary-fixed: '#ffdbc9'
  tertiary-fixed-dim: '#ffb68c'
  on-tertiary-fixed: '#321200'
  on-tertiary-fixed-variant: '#763400'
  background: '#f9f9ff'
  on-background: '#181c22'
  surface-variant: '#e0e2eb'
typography:
  headline-lg:
    fontFamily: Inter
    fontSize: 32px
    fontWeight: '700'
    lineHeight: 40px
  headline-md:
    fontFamily: Inter
    fontSize: 24px
    fontWeight: '600'
    lineHeight: 32px
  body-lg:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '400'
    lineHeight: 24px
  body-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
  label-md:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
---

# Azure Modern Design System

## Brand & Style
The brand identity is professional, cool, and trustworthy, anchored in a blue-centric aesthetic. The personality is "Corporate Modern"—reliable and balanced, drawing inspiration from high-quality interface guidelines. It aims to evoke a sense of stability and technological precision. The style focuses on clarity, utilizing Inter's neutral character to communicate efficiency.

## Colors
The color palette is anchored by a vibrant Primary Blue (#1275e2), used for key actions and brand presence. The Secondary color is a muted, desaturated blue-grey (#5f78a3) that provides professional balance. A Tertiary burnt orange (#c55b00) is used sparingly for accents. The Neutral palette (#74777f) ensures structural elements maintain optimal legibility and a sophisticated feel.

## Typography
The system uses Inter across all levels to ensure maximum readability and a clean, contemporary look.
- **Headlines:** Set in Inter, bold (700) or semi-bold (600), providing a strong hierarchy.
- **Body:** Set in Inter (400), optimized for readability with 1.5x line heights.
- **Labels:** Set in Inter (500), used for small UI elements and data points.

## Layout & Spacing
The layout follows a fluid grid system that prioritizes a consistent 8px rhythm. 
- **Grid:** 12-column fluid grid for desktop.
- **Gutters:** 16px standard gutter.
- **Margins:** 24px desktop margins, 16px mobile margins.
- **Scaling:** Spacing units scale based on a factor of 2.

## Elevation & Depth
Depth is conveyed through a combination of tonal layers and soft, ambient shadows. We use subtle surface-container tiers to separate content sections. Shadows are highly diffused with low opacity, utilizing a slight blue tint derived from the neutral palette to ensure they feel integrated into the interface.

## Shapes
The design utilizes a "Rounded" aesthetic to feel approachable and modern.
- **Standard Elements:** 0.5rem (8px) radius (e.g., buttons, inputs).
- **Large Elements:** 1rem (16px) or 1.5rem (24px) radius (e.g., cards, modals).

## Components
- **Buttons:** Feature 8px rounded corners, utilizing the Primary Blue for high-priority actions.
- **Input Fields:** Use the Neutral border color with an 8px radius; focus states are highlighted with a Primary Blue stroke.
- **Cards:** Use 16px rounded corners with a subtle ambient shadow to elevate content.
- **Chips & Tags:** Often pill-shaped, using secondary colors for categorization.
- **Selection Controls:** Checkboxes and radio buttons use the primary blue for active states.
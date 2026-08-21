---
name: Modern Professional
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
    fontFamily: Arimo
    fontSize: 32px
    fontWeight: '700'
    lineHeight: 40px
  headline-md:
    fontFamily: Arimo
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
spacing:
  base: 8px
  xs: 4px
  sm: 8px
  md: 16px
  lg: 24px
  xl: 32px
  gutter: 16px
  margin: 24px
---

# Design System: Modern Professional

## Brand & Style
The brand identity has transitioned from an aggressive, high-energy industrial feel to a "Modern Professional" aesthetic. This style prioritizes reliability, clarity, and trust. By shifting to a cool-toned palette and utilizing rounded forms, the interface now feels more approachable and technologically sophisticated. 

The design draws from **Modern Corporate** influences, balancing clean layouts with soft edges to create an environment that feels both stable and contemporary. It aims to evoke a sense of calm efficiency for the user.

## Colors
The color palette is anchored by a deep, trustworthy primary blue (#1275e2), shifting the brand away from its previous orange-dominant identity. 

- **Primary**: #1275e2. A vibrant blue used for key actions, active states, and brand recognition.
- **Secondary**: #5f78a3. A muted slate blue provides support for less prominent UI elements, maintaining a professional tone.
- **Tertiary**: #c55b00. An accent of rust orange is used sparingly to draw attention to specific highlights or notifications, providing a warm contrast to the cool primary tones.
- **Neutral**: #74777f. A cool-toned grey ensures that surfaces and text remain legible and anchored within the professional theme.

## Typography
The typography system uses a pairing of Arimo and Inter to enhance readability and professional character. 

- **Headlines (Arimo)**: Sturdy and neutral, used for all structural headings.
- **Body & Labels (Inter)**: Highly legible and optimized for screens, used for all instructional text and data.
- **Scaling**: A standard 8px-based scale is used to ensure hierarchy is clear across all device sizes.

## Layout & Spacing
The system utilizes a fluid grid with a consistent 8px rhythm. Content is organized into a 12-column layout for desktop, transitioning to 4 columns for mobile devices. 

- **Margins & Gutters**: Desktop layouts use 24px margins and 16px gutters to ensure clear separation of content.
- **Rhythm**: All vertical and horizontal padding follows the 8px base unit (2, 4, 8, 16, 24, 32), creating a predictable and balanced visual flow.

## Elevation & Depth
Depth is communicated through tonal layering and soft ambient shadows. Instead of harsh borders, surfaces use subtle elevation changes to indicate hierarchy. 

- **Surface Tiers**: Base surfaces use the neutral background, while elevated cards or containers use a slightly lighter tonal value.
- **Shadows**: Low-opacity, diffused shadows are applied to floating elements like menus and modals to lift them off the page without creating visual clutter.

## Shapes
The design system has moved away from sharp edges to a more approachable, rounded language. 

- **Standard Components**: Buttons, inputs, and cards use a base roundedness of 0.5rem (8px).
- **Large Containers**: Modals and large sections use a more pronounced 1rem (16px) corner radius.
- **Interactive Elements**: Buttons and inputs feel soft yet structured, avoiding the harshness of 90-degree corners.

## Components
- **Buttons**: Primary buttons are filled with the primary blue (#1275e2) and feature 8px rounded corners. Text is set in Inter Medium.
- **Inputs**: Text fields use a subtle neutral border with a light grey fill, transitioning to a primary blue border on focus.
- **Cards**: Cards are the primary container, using a white or light-grey background with a soft 1rem corner radius and a subtle ambient shadow.
- **Chips/Tags**: Small, rounded indicators used for categorization, utilizing the secondary slate blue or tertiary orange depending on priority.
- **Lists**: Clean, row-based layouts with 16px padding and thin neutral dividers.
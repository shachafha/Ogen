# Mobile UI Design

This document describes the production mobile web UI for Ogen: indoor localization and navigation using VLM-based localization and graph routing.

## Product Principles

- **Mobile first:** the primary flow is phone-in-hand navigation.
- **Accessible by default:** large touch targets, strong contrast, readable live instructions, voice-output hooks.
- **Low friction:** each flow moves through one primary action at a time.
- **Trustworthy feedback:** the app clearly shows when it is analyzing, where it thinks the user is, and what route it computed.
- **Map plus instructions:** visual route feedback is paired with step-by-step text for blind, low-vision, and sighted users.

## Screen Structure

The app uses a fixed bottom tab bar:

- **Floors:** floor selection, preview, creation, and node editing entry point.
- **Locate:** capture or upload an image and display localization results.
- **Navigate:** known-location routing, unknown-location routing, and live navigation mode.
- **Settings:** voice guidance, high-contrast map, and large-instruction preferences.

## Core Flows

### Floor Management

1. User opens **Floors**.
2. Saved floors appear as cards with mini map previews, building/level metadata, node count, and update status.
3. User selects a floor.
4. The selected floor opens in a larger map card.
5. User can start localization or enter edit mode.
6. Create-floor action opens a bottom sheet:
   - upload floor plan
   - place nodes on map
   - capture four images per node
   - generate descriptions using `app/domain/localization/prompts/image_description_prompt.txt`
   - index in the shared Pinecone index with `floor_id` metadata

### Localization

1. User opens **Locate**.
2. Camera card prompts the user to capture surroundings with stable landmarks.
3. User taps **Take photo** to open the phone camera, or **Choose image** to upload an existing image.
4. Loading overlay says **Analyzing image…**.
5. Result bottom sheet shows:
   - predicted node
   - facing direction
   - confidence
   - short explanation
   - action to navigate from the predicted location
6. Map highlights the current node.

### Navigation From Known Location

1. User opens **Navigate** and selects **Known**.
2. User selects current node and destination node.
3. User taps **Compute route**.
4. Loading state says **Computing route…**.
5. Map highlights current node, destination, and graph route.
6. Step list gives concise instructions.

Nodes are stable numbered graph locations, not guaranteed human-readable names. The UI should show `Node 3` as the source of truth. If a VLM or mapper can infer a nearby label, such as a room name, it appears only as a secondary **nearby hint**.

### Navigation From Unknown Location

1. User opens **Navigate** and selects **Unknown**.
2. User captures a new image with the phone camera or uploads an image.
3. App runs localization, extracts predicted node and facing direction, then routes to the selected destination.
4. Loading state says **Localizing and computing route…**.
5. Output combines localization context, route map, and steps.

### Live Navigation

1. User selects **Live**.
2. Screen emphasizes one large next-step instruction.
3. Voice guidance toggle is available as a design hook.
4. Primary actions are **Repeat** and **Next step**.

## Component Breakdown

Implemented in `frontend/src/components/`:

- `AppShell`: page frame and bottom navigation.
- `BottomNavigation`: fixed mobile tab system.
- `BottomSheet`: destination/result/create-floor panels.
- `Button`: primary, secondary, ghost, and danger button variants.
- `FloorMap`: pan/zoom-ready map surface with nodes, edges, route highlighting, and current-location state.
- `FloorCard`: saved floor preview card.
- `CameraCard`: capture/upload action surface.
- `QuickStartGuide`: first-run onboarding adapted from the sibling `Mobile Indoor Navigation App`.
- `LocationResultCard`: polished localization result summary adapted from the sibling app.
- `NavigationStepCard`: large live-navigation instruction card adapted from the sibling app.
- `LoadingOverlay`: full-screen loading state for image analysis and routing.
- `NodePicker`: accessible node selector.
- `StepList`: route instruction list and larger live-mode presentation.

Implemented in `frontend/src/screens/`:

- `FloorsScreen`
- `LocateScreen`
- `NavigateScreen`
- `SettingsScreen`

## Page Structure

The current implementation uses tab-based routing inside `frontend/src/App.tsx`:

```text
/
  Floors tab
  Locate tab
  Navigate tab
  Settings tab
```

If this becomes a Next.js app, map tabs to routes:

```text
/floors
/locate
/navigate
/settings
```

## Styling Approach

Styling lives in `frontend/src/styles.css`.

The visual system uses:

- white surfaces on a cool light background
- dark navy live-navigation surfaces
- blue primary action color
- green success/current-location state
- amber turn-warning state
- 8px max radius for cards and controls
- strong borders and shadows for hierarchy
- safe-area padding for mobile browsers
- reduced-motion support

The CSS is organized like a small component system. It can be migrated to Tailwind utility classes later, but currently avoids needing a Tailwind build step before the frontend dependencies are installed.

The current UI borrows selected interaction patterns from the sibling `../Mobile Indoor Navigation App` project: animated first-run guide, richer floor cards, inline localization states, and the large live-navigation step card. The implementation stays adapted to Ogen's data model: numbered nodes are primary, nearby place names are only hints, and four-direction node image capture remains required for mapping.

## Interaction Details

- Bottom sheets slide from the bottom and use a scrim.
- Screens fade and rise slightly on tab changes.
- Loading overlays block interaction while analysis or route computation is in progress.
- Map nodes have clear current, selected, and route states.
- Map container uses `touch-action: pan-x pan-y pinch-zoom` to support mobile gestures.
- Buttons and controls use at least 44px touch targets.
- Live mode uses larger instruction text and repeat/next controls.

## Integration Points

Replace mock actions in `frontend/src/App.tsx` with calls to the FastAPI backend:

- `POST /v1/floors`
- `POST /v1/floors/{floor_id}/localize`
- `POST /v1/floors/{floor_id}/navigate/known`
- `POST /v1/floors/{floor_id}/navigate/unknown`

The unknown-navigation screen maps directly to:

```text
image -> localization -> node -> navigation -> instructions
```

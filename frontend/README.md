# Ogen Mobile Web

Mobile-first React UI for floor management, localization, navigation, and live guidance.

## Local Development

Install dependencies from the frontend directory:

```bash
npm install
npm run dev
```

For phone testing from the repo root:

```bash
npm --prefix frontend run dev:phone
```

Open the `Network` URL that Vite prints, for example `http://192.168.1.42:5173`.

Build:

```bash
npm run build
```

The current UI uses mock data in `src/data/mockData.ts`. Replace the actions in `src/App.tsx` with FastAPI calls when backend credentials and runtime services are configured.

The visual patterns are adapted from the sibling `../Mobile Indoor Navigation App` prototype, but the data model remains Ogen-specific: numbered nodes, optional nearby hints, and required four-direction node capture.

## Implemented Screens

- Floors
- Locate
- Navigate
- Settings

See `../docs/mobile-ui-design.md` for the product design, flows, component breakdown, and interaction details.

module.exports = {
  forbidden: [
    {
      name: "no-circular",
      severity: "error",
      comment: "A cycle between files makes neither testable alone.",
      from: {},
      to: { circular: true },
    },
    {
      name: "no-orphans",
      severity: "error",
      comment: "A file nothing imports and that imports nothing is dead.",
      from: {
        orphan: true,
        pathNot: ["\\.d\\.ts$", "(^|/)vite\\.config\\.ts$", "(^|/)vitest\\.config\\.ts$", "\\.test\\.ts$", "(^|/)tools/"],
      },
      to: {},
    },
    {
      name: "contract-is-a-leaf",
      severity: "error",
      comment: "The contract is the shapes the server and the cubes share; it depends on no cube and no framework.",
      from: { path: "^contract/" },
      to: { path: "^(?!contract/)[^/]+/" },
    },
    {
      name: "cubes-do-not-reach-up",
      severity: "error",
      comment: "A cube never imports the shell.",
      from: { path: "^(?!factory/)[^/]+/" },
      to: { path: "^factory/" },
    },
    {
      name: "cubes-have-no-framework",
      severity: "error",
      comment: "A cube not yet rebuilt on the kit stays plain TypeScript over the DOM; the kit and the cubes rebuilt on it are React.",
      from: { path: "^(?!factory/|kit/|briefing/|floor/|feature/|work/|compare/|review/)[^/]+/" },
      to: { path: "node_modules/(react|react-dom|@base-ui)/" },
    },
    {
      name: "base-ui-through-the-kit",
      severity: "error",
      comment: "A cube gets Base UI parts from the kit, already styled by the tokens, never directly.",
      from: { path: "^(?!factory/|kit/)[^/]+/" },
      to: { path: "node_modules/@base-ui/" },
    },
    {
      name: "kit-is-generic",
      severity: "error",
      comment: "The kit knows nothing about runs, tickets or the factory: it imports no other package of the workspace.",
      from: { path: "^kit/" },
      to: { path: "^(?!kit/)[^/]+/", pathNot: "node_modules" },
    },
    {
      name: "view-models-are-plain",
      severity: "error",
      comment:
        "A screen's model.ts turns data into words and numbers. It imports no React, no Base UI and no kit part, so it is tested without a page.",
      from: { path: "/src/(model|words)\\.ts$" },
      to: { path: "(^kit/|node_modules/(react|react-dom|@base-ui)/)" },
    },
    {
      name: "work-parts-know-no-screen",
      severity: "error",
      comment:
        "The parts that give a run, a question or a warning its words are shared by every screen, so they import only the contract and the kit.",
      from: { path: "^work/" },
      to: { path: "^(?!work/|contract/|kit/)[^/]+/", pathNot: "node_modules" },
    },
    {
      name: "cube-edges",
      severity: "error",
      comment:
        "A cube depends on the contract, and the briefing and timeline cubes on the ones they are built from (hold, briefing, transcript, status).",
      from: { path: "^(?!contract/|factory/)([^/]+)/", pathNot: "^(briefing|floor|timeline|capacity|stages|compare|landing|review)/" },
      to: { path: "^(?!contract/|kit/|factory/|node_modules/)[^/]+/", pathNot: "^$1/" },
    },
  ],
  options: {
    doNotFollow: { path: "node_modules" },
    tsConfig: { fileName: "tsconfig.json" },
    tsPreCompilationDeps: true,
    enhancedResolveOptions: { exportsFields: ["exports"], conditionNames: ["types", "import", "default"] },
    exclude: { path: "(^|/)(dist|built)/" },
  },
};

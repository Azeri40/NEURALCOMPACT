export type Part = [number, number, string, string];
type Profile = {
  title: string;
  kind: string;
  principle: string;
  source: string;
  domain: string;
  physics: string;
  limit: string;
  parts: Part[];
  example: string;
  story: string;
  use: string;
  question: string;
  refs: [string, string][];
};
const source: Part = [86, 115, 'Source', 'The source sets the reference for gate and drain bias.'];
const drain: Part = [
  283,
  115,
  'Drain',
  'The drain collects channel current. Its voltage is swept independently of the gate.',
];
export const profiles: Record<string, Profile> = {
  gaa: {
    title: 'Gate-all-around transistor',
    kind: 'Logic',
    principle:
      'A gate wrapped around the channel controls the potential from every side. A FinFET leaves the bottom face of its fin ungated. The extra control helps suppress leakage as channels get shorter.',
    source: '3D TCAD simulations · 17 geometries',
    domain: 'Gate lengths 10–20 nm, radii 2–5 nm and oxides 0.5–1.5 nm. Gate and drain biases span 0–0.5 V.',
    physics:
      'The network scales current by the wire radius. A smooth tanh factor forces zero current at zero drain bias. The export computes gate capacitance from cylindrical geometry.',
    limit:
      'The data covers forward bias. Reverse operation and source–drain exchange symmetry have not been established. The schematic illustrates stacked channels while the model uses a wire radius.',
    parts: [
      [
        181,
        114,
        'Gate',
        'The conducting gate surrounds the insulated channel and controls the barrier to carrier flow.',
      ],
      [
        243,
        87,
        'Channel',
        'Carriers travel through silicon. Increasing the radius changes the perimeter available for conduction.',
      ],
      [81, 110, 'Source', 'The source supplies carriers to the gated region.'],
      [
        290,
        145,
        'Drain',
        'A positive drain bias draws carriers through the channel. The DC sweep records the resulting current.',
      ],
    ],
    example: 'Samsung · 3 nm logic',
    story:
      'Samsung began production with gate-all-around nanosheets in 2022. Engineers can vary sheet width to trade drive current against power. The 3 nm process label and our 15 nm physical gate length describe different quantities.',
    use: 'In a logic inverter, the transistor must discharge a load quickly while leaking little current when idle. The DC sweep shows drive strength. The loaded pulse shows how that current changes the output voltage over time.',
    question:
      'At 0.5 V drain bias, compare the two curves near the top of the sweep. Does the stronger device pull the loaded drain lower?',
    refs: [
      [
        'Samsung · Production announcement',
        'https://news.samsung.com/global/samsung-begins-chip-production-using-3nm-process-technology-with-gaa-architecture',
      ],
      [
        'IBM Research · Scaling beyond FinFET',
        'https://research.ibm.com/publications/stacked-nanosheet-gate-all-around-transistor-to-enable-scaling-beyond-finfet',
      ],
    ],
  },
  mosfet_45nm: {
    title: 'Planar CMOS transistor',
    kind: 'Logic',
    principle:
      'Gate voltage attracts charge to the semiconductor surface and creates a conducting path between source and drain. The same gate stores charge, so switching speed depends on capacitance as well as current.',
    source: 'MESD2.0 circuit simulations · 7 conditions',
    domain:
      'The 45 nm base uses the typical corner at 25 °C. Transfer cases include fast and slow corners, 125 °C and 40, 15 and 7 nm nodes.',
    physics:
      'A shared network predicts drain current and gate capacitance. The current vanishes at zero drain bias and a softplus output keeps capacitance positive.',
    limit:
      'The export splits differential gate capacitance equally between drain and source. It does not fit a complete multi-terminal charge model. Each transferred instance has its own calibration.',
    parts: [
      [186, 87, 'Gate', 'Gate bias controls how much charge accumulates at the surface.'],
      [
        152,
        123,
        'Dielectric',
        'The insulating layer separates the gate from the channel. Its electrical thickness affects capacitance.',
      ],
      source,
      drain,
    ],
    example: 'Intel · 45 nm Core processors',
    story:
      'Intel’s Penryn generation used a high-k gate dielectric and a metal gate. The dielectric allowed strong capacitive coupling with a physically thicker insulating film, reducing gate leakage.',
    use: 'Timing engineers check fast and slow manufacturing corners because a logic path that meets timing at room temperature may behave differently when hot. The notebook separates process and temperature transfers from the base fit.',
    question:
      'Compare the 45 nm and transfer results. Does a low current error also imply a low capacitance error?',
    refs: [
      [
        'Intel · 45 nm Core architecture',
        'https://www.intel.com/content/dam/doc/white-paper/45nm-next-generation-core-microarchitecture-white-paper.pdf',
      ],
      ['IEEE · High-k and metal gates', 'https://ieeexplore.ieee.org/abstract/document/6212925'],
      [
        'SJTU · MESD simulation dataset',
        'https://github.com/SJTU-YONGFU-RESEARCH-GRP/MESD-MOSFET-Electrical-Simulation-Dataset',
      ],
    ],
  },
  tft: {
    title: 'Oxide thin-film transistor',
    kind: 'Displays',
    principle:
      'The gate changes the carrier population in a thin oxide semiconductor. A display backplane uses a transistor at each pixel to control when a pixel charges or how much current it receives.',
    source: 'Stuttgart IGM measurements via PyTFT · 2 dies',
    domain:
      'A1 and B1 dies at 10 µm width and 5, 10 or 20 µm channel length. Gate bias spans −10 to 20 V and drain bias spans 0–20 V.',
    physics:
      'Width divided by length scales the current. A smooth gate-dependent conductance and a drain-bias factor enforce zero current at zero drain voltage.',
    limit:
      'The data describes static transfer and output sweeps. The loaded pulse checks the external circuit. Light exposure, aging and bias-stress shifts are outside the fit.',
    parts: [
      [183, 99, 'Gate', 'The gate controls carrier density in the oxide film.'],
      [
        199,
        138,
        'Oxide channel',
        'The narrow conducting film connects the two contacts. Changing its length alters the current.',
      ],
      source,
      [
        206,
        184,
        'Substrate',
        'The supporting surface carries the patterned thin films. The drawing omits pixel wiring.',
      ],
    ],
    example: 'Sharp · IGZO displays',
    story:
      'Sharp uses indium gallium zinc oxide technology in display backplanes. Low off-state current helps a pixel retain charge between refreshes. The project curves describe the supplied oxide samples, not a specific Sharp panel.',
    use: 'In an LCD pixel the switch must charge a capacitor during a short row-selection interval and isolate it afterwards. In an OLED pixel, the drive transistor also sets brightness through its current.',
    question:
      'Compare dies A1 and B1 at the same length before comparing channel lengths. This separates die variation from geometry.',
    refs: [
      [
        'Sharp · IGZO display technology',
        'https://global.sharp/corporate/info/outline/corporate-guide-en.pdf#page=10',
      ],
      ['Nature · Transparent oxide TFTs', 'https://www.nature.com/articles/nature03090'],
      ['PyTFT · Measurement repository', 'https://github.com/ArpanBiswas99/PyTFT'],
    ],
  },
  reram: {
    title: 'Resistive random-access memory',
    kind: 'Memory',
    principle:
      'A voltage sweep can form or disrupt a conductive path through an insulating film. The same voltage can produce two currents depending on the path taken to reach it. The recurrent network remembers that history.',
    source: 'Bipolar current–voltage sweeps · 3 widths',
    domain:
      'Widths of 5, 10 and 15 nm. The supplied sweep spans −3.3 to 3 V. The CSV records current magnitude and width in metres.',
    physics:
      'The recurrent state uses previous voltage and current information. The export exponentiates the predicted log magnitude and applies a smooth polarity factor that vanishes at zero voltage.',
    limit:
      'Use the companion deck to advance state in sample order. The sweep does not determine retention, endurance or switching speed under other pulse protocols.',
    parts: [
      [157, 55, 'Top electrode', 'The top terminal applies programming or read voltage across the stack.'],
      [
        198,
        121,
        'Filament',
        'The dotted path represents a conductive bridge. A gap in that path raises resistance.',
      ],
      [253, 90, 'Switching film', 'The insulating oxide hosts defects whose motion can change conductance.'],
      [169, 192, 'Bottom electrode', 'The return electrode completes the current path.'],
    ],
    example: 'Weebit Nano · Embedded ReRAM',
    story:
      'Weebit describes a bit cell with an oxide switching film between electrodes. Forming and interrupting a filament lets a circuit distinguish low and high resistance states.',
    use: 'An embedded controller can read stored settings by sensing cell current. In neuromorphic research, arrays can instead represent weights with conductance levels. That use requires checking variability and intermediate states.',
    question:
      'Follow the signed current in sample order. Compare the returning sweep with the outward sweep before interpreting any difference as fit error.',
    refs: [
      ['Weebit Nano · Oxide bit cell', 'https://www.weebit-nano.com/technology/reram-bitcell/'],
      [
        'Nature Materials · Resistive devices for neuromorphic computing',
        'https://www.nature.com/articles/s41563-017-0001-5',
      ],
    ],
  },
  feram: {
    title: 'Ferroelectric memory capacitor',
    kind: 'Memory',
    principle:
      'An electric field can reverse the polarization of a ferroelectric film. When the field returns to zero, a residual polarization can remain. The two orientations provide a way to store a bit.',
    source: 'HfO₂ capacitor measurements · 10 frequencies',
    domain:
      '13 nm film, 100–1,000 Hz in 100 Hz steps and approximately ±4 V. The training workflow uses the frequency sweeps.',
    physics:
      'The GRU predicts polarization. Its rate of change, multiplied by effective area, determines switching current. Large changes in polarization produce current peaks.',
    limit:
      'The deck advances one sample at a time. For comparison with the notebook, adjacent interval currents are averaged to estimate the centered derivative. Temperature transfer is outside this benchmark.',
    parts: [
      [156, 55, 'Top plate', 'Driving this plate creates an electric field across the film.'],
      [246, 90, 'Domains', 'Arrows illustrate regions with different polarization orientations.'],
      [181, 123, 'HfO₂ film', 'Polarization changes as the applied voltage passes through the switching region.'],
      [193, 191, 'Bottom plate', 'Charge flows in the external circuit to screen the changing polarization.'],
    ],
    example: 'Texas Instruments · MSP430FR5994',
    story:
      'This microcontroller integrates nonvolatile FRAM. A battery-powered logger can preserve readings through a power interruption. The commercial part illustrates the application. Our measured sample is a separate hafnium oxide capacitor.',
    use: 'A memory circuit senses charge released during a read. The timing of the switching current matters as much as the final polarization. Changing frequency exposes how quickly the material responds.',
    question:
      'Compare the polarization and interval-current plots at 100 Hz and 1 kHz. Which samples show the steepest polarization changes?',
    refs: [
      ['TI · MSP430FR5994 data sheet', 'https://www.ti.com/lit/ds/symlink/msp430fr5994.pdf'],
      ['Nature · Ferroelectricity in ultrathin films', 'https://www.nature.com/articles/s41586-020-2208-x'],
    ],
  },
  mtj: {
    title: 'Magnetic tunnel junction',
    kind: 'Spintronics',
    principle:
      'Electrons tunnel through a thin barrier between two magnetic layers. Parallel magnetizations give lower resistance than antiparallel magnetizations. A spin-polarized write current can rotate the free layer.',
    source: 'LLGS trajectories and stochastic switching trials',
    domain:
      'Trajectory diameters span 32–50 nm at 300 K, with currents from 1.5 to 3.5 times the critical current. The switching trials also include 350 K.',
    physics:
      'The neural ODE uses cross products tangent to the magnetization sphere. The export reconstructs the axial component from a bounded tanh coordinate and applies the initial angle.',
    limit:
      'The SPICE model follows the deterministic ODE. The notebook’s separate flow predicts a distribution of switching times. A deterministic trace cannot establish write failure probability.',
    parts: [
      [245, 90, 'Free layer', 'Spin torque changes the direction of this layer during a write.'],
      [177, 122, 'Tunnel barrier', 'Electrons tunnel through an ultrathin MgO film.'],
      [243, 156, 'Reference layer', 'Its magnetization provides a fixed direction for the resistance readout.'],
      [156, 55, 'Contact', 'Current enters the stack through an electrical contact.'],
    ],
    example: 'Everspin · Persistent storage',
    story:
      'Everspin describes a 1 Gb STT-MRAM device with a DDR4-like interface for enterprise storage. A persistent buffer can retain data during loss of power.',
    use: 'A designer has to choose a write pulse long enough for reliable reversal. The resistance trajectory describes a single deterministic switch. Trial statistics address the spread in switching time.',
    question:
      'Compare 2.1 and 3.0 times the critical current. Inspect when resistance falls from its high state and how quickly it settles.',
    refs: [
      ['Everspin · STT-MRAM technology', 'https://www.everspin.com/stt-mram-technology'],
      [
        'IBM Research · Perpendicular junction switching',
        'https://research.ibm.com/publications/spin-torque-switching-of-20-nm-magnetic-tunnel-junctions-with-perpendicular-anisotropy',
      ],
    ],
  },
  gan_rf: {
    title: 'GaN RF power amplifier',
    kind: 'Radio frequency',
    principle:
      'A gallium nitride transistor converts DC power into a larger radio signal. Gain and phase depend on the recent signal envelope. The model tracks this memory with sequences of in-phase and quadrature samples.',
    source: 'OpenDPD laboratory captures · 3 sequences',
    domain:
      '200 MHz modulation bandwidth. APA captures use 983.04 MS/s and DPA uses 800 MS/s. I and Q describe complex baseband samples.',
    physics:
      'The temporal network derives complex tap gains from magnitude history. A common rotation of the input phase rotates the output by the same angle. Causal taps use present and past samples.',
    limit:
      'The export covers the TCN. The FNO remains a notebook benchmark. The sampled deck checks the first 128 test samples and does not simulate a transistor-level RF carrier circuit.',
    parts: [
      [177, 100, 'Gate fingers', 'Multiple gate fingers control parallel sections of the channel.'],
      [203, 137, 'Channel', 'A conducting electron layer carries the modulated drain current.'],
      source,
      [
        283,
        114,
        'Drain',
        'The matching network takes amplified power from this terminal. The model ports instead represent baseband I and Q.',
      ],
    ],
    example: 'Qorvo · 5G base stations',
    story:
      'Qorvo developed the QPB3810 GaN amplifier module for massive-MIMO radios. A base station needs efficient amplification while limiting distortion that spills into adjacent channels.',
    use: 'Digital predistortion adjusts the waveform before amplification. A behavioral model helps engineers estimate how the amplifier will change the signal and whether the correction improves spectral purity.',
    question:
      'Compare I and Q separately. A change in both components can indicate a change in gain, phase or both. Use the notebook spectra to assess adjacent-channel leakage.',
    refs: [
      [
        'Qorvo · 5G amplifier modules',
        'https://www.qorvo.com/about/news-events/news-releases/2023/qorvo-delivers-next-generation-pa-modules-for-5g-mmimo-wireless-systems',
      ],
      ['IEEE · OpenDPD benchmark', 'https://ieeexplore.ieee.org/abstract/document/10558162'],
      ['OpenDPD · Datasets and models', 'https://github.com/lab-emi/OpenDPD'],
    ],
  },
};

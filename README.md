![DirtLENS logo](https://github.com/JenkemChic/DirtLENS/raw/refs/heads/master/logo.png)

# DirtLENS · PRTYP 3

[![Full-color rotation of DirtLENS PRTYP 3 showing the recessed camera, RGBW ring and angled LCD](./assets/dirtlens-prtyp-3.webp)](https://jenkemchic.github.io/daniel.ross/DirtLENS-PRTYP-3.html)

**[Explore the interactive 3D model](https://jenkemchic.github.io/daniel.ross/DirtLENS-PRTYP-3.html)**

I created DirtLENS to make soil color easier to document during archaeological fieldwork. I started with a borescope inside a light chamber so I could examine soil and geological materials under consistent illumination. That first design evolved into a handheld utility with its own camera, lighting, and display.

For PRTYP 3, I focused on a problem I encounter when recording a soil profile. A single area of an excavation wall can contain both the dominant soil color and a distinct second color. An average can fall somewhere between the two and describe neither. DirtLENS now marks where each reading comes from and displays both Munsell estimates alongside the soil image.

## Key Features

- **Two-color sampling.** OpenCV places a sampling circle inside the dominant color region. A second circle appears when another region is large enough and visually distinct. The first reading stays visible alongside the second.
- **Munsell readout.** A black sidebar pairs each color swatch with its Munsell hue, value, and chroma. I reviewed the labels against the printed charts and expanded the reference table to 107 colors across 10YR, 7.5YR, 5YR, and 2.5YR.
- **Background filtering.** During tests with the Munsell book, white space between chips sometimes registered as a second soil color. DirtLENS now filters out near-neutral backgrounds, deep black, and colors too far from the reference table, including saturated blue.
- **Controlled illumination.** The white channel of the RGBW ring runs at half brightness for a ten-second sampling window. Fixed exposure, gain, white balance, and color correction keep the camera settings consistent as different materials enter the frame.
- **HOLD.** The display freezes the image, sampling circles, swatches, and Munsell labels together. A black-and-white badge inspired by an archaeological north arrow appears in the upper right. It currently marks **North Wall** as a placeholder. Automatic wall direction is still in development.
- **Bluetooth field notes.** Each HOLD can send a timestamped text record with the wall label and available Munsell readings. I received a printout on a Linux desktop and paired an Android phone. Phone delivery is still being tested.
- **Onboard and remote viewing.** The LCD and a remote MPV window can display the same camera feed simultaneously. The display uses the newest complete frame to reduce lag as the utility moves across a surface.

## Hardware Highlights

The custom chassis is part of the measuring system. It fixes the camera, light ring, and sample opening in relation to one another and shields the viewing area from ambient light.

- A Raspberry Pi Zero 2 W runs the Python application and handles Bluetooth communication.
- A ribbon-connected OV5647 camera with motorized focus looks down the chamber.
- A 12-pixel RGBW ring illuminates the sample through the reflective chamber.
- A 2-inch, 320 × 240 color LCD replaces the earlier round display, leaving room for two swatches beside the live image.
- The utility starts automatically at power-up. One physical button controls illumination, HOLD, and a shutdown prompt that requires confirmation. This replaces the earlier three-click shutdown control.

## Field Use

On an excavation wall, a brown soil matrix may contain a lighter patch or a reddish mottle. With PRTYP 3, I can hold the reading, move the utility away from the wall, and still see which part of the profile produced each color estimate. The onboard display works independently of a phone, computer, or network connection.

I used a gray reference inside the chamber to adjust white balance. The next step is to check the estimated readings against physical Munsell chips under the current lighting, especially where neighboring hues are difficult to distinguish. The results depend on the geometry and lighting of this particular prototype.

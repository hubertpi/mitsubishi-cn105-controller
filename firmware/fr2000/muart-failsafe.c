//******************************************************************************
//
// SPDX-FileCopyrightText: 2024 Kevin P. Fleming muart-failsafe@kevin.km6g.us
//
// SPDX-License-Identifier: GPL-3.0-only
//
//******************************************************************************
//
// Firmware for the MUART Failsafe devices.
// Copyright (C) 2024 Kevin P. Fleming
//
// This program is free software: you can redistribute it and/or
// modify it under the terms of version 3 of the GNU General Public
// License as published by the Free Software Foundation.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with this program.  If not, see <https://www.gnu.org/licenses/>.
//
//******************************************************************************
//
// Configuration and Resources Used
//
// ACLK = default, REFO ~32768Hz, DCO = 2MHz
//
// Digital I/O - production board
//
//   P1.0 - INPUT_SEL output, active low, external pullup (open drain)
//          low output routes UART signals to host
//
//   P1.1 - HOST_ACTIVE input, active low, internal pullup
//          falling edge triggers interrupt
//
//   P1.3 - HOST_RESET output, active low, external pullup (open drain)
//          low output resets host CPU
//
// Digital I/O - MSP-EXP430FR2311 LaunchPad Dev Kit
//
//   P1.0 - LED 1 (INPUT_SEL) output, active high
//          high output lights LED
//
//   P1.1 - button input, active low, internal pullup
//          falling edge triggers interrupt
//
//   P1.2 - HOST_ACTIVE input, active low, internal pullup
//          falling edge triggers interrupt
//
//   P1.3 - HOST_RESET output, active low, external pullup (open drain)
//          low output resets host CPU
//
//   P2.0 - LED 2 (BOOT) output, active high
//          high output lights LED
//
// Timer B
//
//   ACLK as source (32768Hz), divider at 4*8, counts at 1024Hz
//   Count-up mode, maximum count 4096 (4 seconds)
//   Rollover generates interrupt
//
// Watchdog Timer
//
//   ACLK as source (32768Hz), divider at 512K (16 second period)
//   Timer expiration resets MCU
//
// ----------------------------------------------------------------------
//
//          MSP430FR2000
//         --------------
//        |              |
//        |              |
//        |          P1.0|--> /INPUT_SEL
//        |          P1.1|<-- /HOST_ACTIVE
//        |          P1.3|--> /HOST_RESET
//        |              |
//        |              |
//
// (can be substituted with FR2100, FR2110, or FR2111)
//
//        MSP-EXP430FR2311
//       LaunchPad Dev Kit
//         --------------
//        |              |
//        |              |
//        |          P1.0|--> LED 1
//        |          P1.1|<-- /BUTTON
//        |          P1.2|<-- /HOST_ACTIVE
//        |          P1.3|--> /HOST_RESET
//        |              |
//        |          P2.0|--> LED 2
//        |              |
//        |              |
//
//******************************************************************************

#include <stdint.h>
#include <msp430.h>

#define WDT_CONFIG WDTPW | WDTSSEL__ACLK | WDTIS__512K

// reset the host if it is inactive for more than this number of Timer
// B cycles (4*15 == 60 seconds)
#define MAX_HOST_INACTIVE_CYCLES 15

// the host reset pulse width is 50ms; since the CPU MCLK is 2MHz,
// this requires 50 * 2000 cycles
#define HOST_RESET_CYCLES (50 * 2000L)

static uint8_t host_inactive_cycles = 0;

int main(void)
{
    // Stop watchdog timer
    WDTCTL = WDTPW | WDTHOLD;

    // Digital I/O configuration

#ifndef DEV_KIT // production board

    // Port 1 direction
    // 0 input (open drain output)
    // 1 input
    // 2 output (not used)
    // 3 input (open drain output)
    // 4-7 output (not used)
    P1DIR = ~(BIT0 | BIT1 | BIT3);

    // Port 1 resistors
    // 0 disabled
    // 1 enabled
    // 2-7 disabled
    P1REN = BIT1;

    // Port 1 output level/resistor mode
    // 0 output: low (when enabled)
    // 1 resistor: pullup
    // 2 (not used)
    // 3 output: low (when enabled)
    // 4-7 (not used)
    P1OUT = BIT1;

    // Port 1 interrupt triggers
    // 0 not used
    // 1 falling edge
    // 2-7 not used
    P1IES = BIT1;

    // Port 2 direction
    // 0-7 output (not used)
    P2DIR = ~0;

#else // dev kit

    // Port 1 direction
    // 0 output
    // 1-2 input
    // 3 input (open drain output)
    // 4-7 output (not used)
    P1DIR = ~(BIT1 | BIT2 | BIT3);

    // Port 1 resistors
    // 0 disabled
    // 1-2 enabled
    // 3-7 disabled
    P1REN = BIT1 | BIT2;

    // Port 1 output level/resistor mode
    // 0 output: low
    // 1 resistor: pullup
    // 2 resistor: pullup
    // 3 output: low (when enabled)
    // 4-7 (not used)
    P1OUT = BIT1 | BIT2;

    // Port 1 interrupt triggers
    // 0 not used
    // 1-2 falling edge
    // 3-7 not used
    P1IES = BIT1 | BIT2;

    // Port 2 direction
    // 0 output
    // 1-7 output (not used)
    P2DIR = ~0;

    // Port 2 output level/resistor mode
    // 0 output: high
    // 1-7 not used
    P2OUT = BIT0;

#endif // !DEV_KIT

    // Activate Digital I/O configuration
    PM5CTL0 &= ~LOCKLPM5;

    // Configure Digital I/O interrupts

    // Port 1 interrupt status
    // 1-2 clear pending interrupts
    P1IFG &= ~(BIT1|BIT2);

    // Port 1 interrupt mode
    // 0 disabled
    // 1-2 enabled
    // 3-7 disabled
    P1IE = BIT1 | BIT2;

    // Timer B configuration
    TB0CCTL0 |= CCIE;
    TB0CCR0 = 4096;
    TB0EX0 = TBIDEX__8;
    TB0CTL = ID__4 | TBSSEL__ACLK | MC__UP | TBCLR;

    // Watchdog timer configuration
    WDTCTL = WDT_CONFIG;

    while (1) {
	// Go to LPM3 with interrupts
	__bis_SR_register(LPM3_bits | GIE);
	// for debug purposes
	__no_operation();
    }
}

// Digital I/O Interrupt service routine
__attribute__((interrupt(PORT1_VECTOR))) void Port1(void)
{
    // clear interrupt flags
    P1IFG = 0;

#ifndef DEV_KIT // production board

    // P1.0 output (will drive signal low)
    P1DIR |= BIT0;

#else // dev kit

    // P1.1 output high
    P1OUT |= BIT0;

#endif // !DEV_KIT

    // reset watchdog timer
    WDTCTL = WDT_CONFIG | WDTCNTCL;
    // reset Timer B
    TB0CTL |= TBCLR;

    host_inactive_cycles = 0;
}

// Timer B0 interrupt service routine
__attribute__((interrupt(TIMERB0_VECTOR))) void Timer_B(void)
{
#ifndef DEV_KIT // production board

    // P1.0 input (will float signal high)
    P1DIR &= ~(BIT0);

    // reset watchdog timer
    WDTCTL = WDT_CONFIG | WDTCNTCL;

#else // dev kit

    // P1.0 output low
    P1OUT &= ~(BIT0);
    // P2.0 output low
    P2OUT &= ~(BIT0);

    // if button is not held down
    if (P1IN & BIT1) {
	// reset watchdog timer
	WDTCTL = WDT_CONFIG | WDTCNTCL;
    }

#endif // !DEV_KIT

    // clear interrupt flag
    TB0CCTL0 &= ~(CCIFG);

    if (++host_inactive_cycles > MAX_HOST_INACTIVE_CYCLES) {
	// P1.3 output (will drive signal low)
	P1DIR |= BIT3;

	__delay_cycles(HOST_RESET_CYCLES);

	// P1.0 input (will float signal high)
	P1DIR &= ~(BIT3);

	host_inactive_cycles = 0;
    }
}

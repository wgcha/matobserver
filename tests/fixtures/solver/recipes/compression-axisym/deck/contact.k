*KEYWORD
$ 2D automatic contact, Coulomb FS = FD = &fric, DC = 0 (G3-13). ID notation and implicit RCFORC output: G3-3.
*SET_PART_LIST_TITLE
top platen
       921
      1001
*SET_PART_LIST_TITLE
bottom platen
       922
      1002
$ contact 1: top platen (master, part set 921) - specimen (slave, part set 900)
*CONTACT_2D_AUTOMATIC_SURFACE_TO_SURFACE_ID
$#     cid                                                                 heading
         1top platen
$#    sids      sidm     sfact      freq        fs        fd        dc     membs
       900       921       1.0        50     &fric     &fric       0.0         0
$#  tbirth    tdeath       sos       som       nds       ndm       cof      init
       0.0    1.0E20       1.0       1.0         0         0         0         0
$#      vc       vdc       ipf     slide    istiff   tiedgap    igapcl    tietyp
       0.0      20.0         0         0         0       0.0         0         0
$ contact 2: bottom platen (master, part set 922) - specimen
*CONTACT_2D_AUTOMATIC_SURFACE_TO_SURFACE_ID
         2bottom platen
       900       922       1.0        50     &fric     &fric       0.0         0
       0.0    1.0E20       1.0       1.0         0         0         0         0
       0.0      20.0         0         0         0       0.0         0         0
*END
